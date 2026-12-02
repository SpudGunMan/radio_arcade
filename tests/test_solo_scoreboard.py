"""Challenge scores show own local best alongside best *other station* call."""
import tempfile
import unittest
from pathlib import Path

from radio_arcade.solo_scoreboard import solo_challenge_lines
from radio_arcade.store import SessionStore


class SoloScoreboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store=SessionStore(Path(self.tmp.name)/'board.sqlite')
        self.addCleanup(self.store.close)

    def own(self, points, game_id=19):
        self.store.record_arcade_result(f'GEO-{game_id}-{points}',game_id,
            {'AG7SU':points},performance={'AG7SU':{'score':points,'result':'solo',
                                                'solo':True,'difficulty':'DXCC'}})

    def challenge(self, game_id=19, *, callsign='AG7SU', ids=(19,)):
        return next(row for row in self.store.arcade_solo_challenges(
            callsign, solo_game_ids=ids) if row['game_id']==game_id)

    def test_empty_board_includes_solo_game_with_own_call_and_no_claims(self):
        empty=self.challenge()
        self.assertIsNone(empty['personal_best'])
        self.assertIsNone(empty['heard_best'])
        self.assertEqual(empty['player'],'AG7SU')
        self.assertIsNone(empty['points_to_beat'])
        a,b,target=solo_challenge_lines(empty)
        self.assertIn('AG7SU',a)
        self.assertIn('not played',a)
        self.assertIn('no other station',b)
        self.assertIn('Play a run',target)

    def test_own_best_not_buried_and_heard_claim_keeps_original_callsign(self):
        self.own(650)
        self.store.hear_arcade_scores('N0AAA',[(19,850)],version=2)
        self.store.hear_arcade_scores('N0BBB',[(19,790)],version=2)
        self.store.hear_arcade_scores('K7ABC',[(19,500)],version=2)
        group=self.challenge()
        self.assertEqual(group['personal_best']['player'],'AG7SU')
        self.assertEqual(group['personal_best']['score'],650)
        self.assertEqual(group['personal_best']['source'],'witnessed')
        self.assertEqual(group['heard_best']['player'],'N0AAA')
        self.assertEqual(group['heard_best']['score'],850)
        self.assertEqual(group['heard_best']['source'],'gossip')
        self.assertEqual(group['points_to_beat'],201)
        self.assertIn('AG7SU: 650',solo_challenge_lines(group)[0])
        self.assertIn('N0AAA: 850',solo_challenge_lines(group)[1])
        self.assertIn('201 more',solo_challenge_lines(group)[2])
        self.assertEqual(self.store.arcade_leaderboard()[0]['player'],'N0AAA')
        # A new run must update personal best independently of all claims.
        self.own(900)
        group=self.challenge()
        self.assertEqual(group['personal_best']['score'],900)
        self.assertEqual(group['heard_best']['score'],850)
        self.assertEqual(group['points_to_beat'],0)
        self.assertIn("You're ahead",solo_challenge_lines(group)[2])
        self.own(100)  # Lower rerun never decreases your best.
        self.assertEqual(self.challenge()['personal_best']['score'],900)

    def test_ties_are_stable_and_newer_heard_best_updates_independently(self):
        self.own(800)
        self.store.hear_arcade_scores('N0ZZZ',[(19,800)],version=2)
        self.store.hear_arcade_scores('N0AAA',[(19,800)],version=2)
        self.assertEqual(self.challenge()['heard_best']['player'],'N0AAA')
        self.assertIn('Tied with N0AAA',solo_challenge_lines(self.challenge())[2])
        self.store.hear_arcade_scores('N0ZZZ',[(19,930)],version=2)
        self.assertEqual(self.challenge()['heard_best']['player'],'N0ZZZ')
        self.assertEqual(self.challenge()['points_to_beat'],131)
        self.store.hear_arcade_scores('N0ZZZ',[(19,500)],version=2)
        self.assertEqual(self.challenge()['heard_best']['score'],930)
        self.store.hear_arcade_scores('N0AAA',[(19,1000)],version=2)
        self.assertIn('match the maximum',solo_challenge_lines(self.challenge())[2])

    def test_future_solo_games_are_recognized_without_leaking_multiplayer(self):
        self.own(615,game_id=20)
        self.store.hear_arcade_scores('K7ABC',[(20,680),(17,940)],version=2)
        self.store.hear_arcade_scores('N0BBB',[(17,1000)],version=2)
        ids={row['game_id'] for row in self.store.arcade_solo_challenges('AG7SU',solo_game_ids={19})}
        self.assertEqual(ids,{19,20})
        self.assertEqual(self.challenge(20)['heard_best']['player'],'K7ABC')
        self.assertEqual(self.challenge(20)['points_to_beat'],66)
        self.assertNotIn(17,ids)
        # If a future client knows that game 21 is solo, even a gossip-only
        # record (metrics unavailable to listeners) is still recognized.
        self.store.hear_arcade_scores('N0AAA',[(21,777)],version=2)
        next_game=self.challenge(21,ids=(19,21))
        self.assertEqual(next_game['heard_best']['player'],'N0AAA')
        self.assertIsNone(next_game['personal_best'])

    def test_web_state_and_leaderboard_api_return_same_station_attribution(self):
        import os
        from unittest.mock import patch
        from radio_arcade.practice import PracticeService
        from radio_arcade.settings import Settings
        from radio_arcade.web import WebController
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{'RADIO_ARCADE_HOME':d}):
            web=WebController(Settings(callsign='AG7SU',transport='practice'),
                  service_factory=lambda _:PracticeService('AG7SU'),
                  settings_path=str(Path(d)/'settings.json'))
            try:
                web.engine.store.record_arcade_result('ME-GEO',19,{'AG7SU':650},
                  performance={'AG7SU':{'score':650,'result':'solo','solo':True}})
                web.engine.store.hear_arcade_scores('N0AAA',[(19,850)],version=2)
                status,body=web.dispatch('GET','/api/leaderboard',b'')
                self.assertEqual(status,200)
                row=next(r for r in body['solo_challenges'] if r['game_id']==19)
                self.assertEqual(row['personal_best']['player'],'AG7SU')
                self.assertEqual(row['heard_best']['player'],'N0AAA')
                self.assertEqual(row['points_to_beat'],201)
                status,state=web.dispatch('GET','/api/state',b'')
                self.assertEqual(status,200)
                self.assertEqual(state['solo_challenges'],body['solo_challenges'])
                self.assertEqual(state['leaderboard'][0]['player'],'N0AAA')
            finally:
                web.close()

    def test_many_other_stations_cannot_hide_own_lower_personal_best(self):
        self.own(50)
        for i in range(110):
            self.store.hear_arcade_scores(f'K{i:04d}',[(19,600+i)],version=2)
        group=self.challenge()
        self.assertEqual(group['personal_best']['score'],50)
        self.assertEqual(group['heard_best']['score'],709)
        self.assertEqual(group['heard_best']['player'],'K0109')
        self.assertEqual(group['points_to_beat'],660)


if __name__=='__main__':unittest.main()
