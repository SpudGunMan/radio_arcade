"""Geo-Challenge: offline geography, proximity/time scoring and gossip bests."""
import math
import tempfile
import unittest
from pathlib import Path

from radio_arcade.geo_challenge import (
    GAME_ID, ROUNDS, MODES, GeoChallenge, distance_km, question_pool, score_guess,
)
from radio_arcade.store import SessionStore
from radio_arcade.score_gossip import encode_gossip, decode_gossip


class Clock:
    def __init__(self):self.seconds=1000.
    def __call__(self):return self.seconds
    def advance(self, seconds):self.seconds+=seconds


class GeoChallengeTests(unittest.TestCase):
    def test_question_bank_is_local_complete_and_unambiguous(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                pool=question_pool(mode)
                self.assertGreaterEqual(len(pool),190 if mode in ('country','capital') else 330)
                self.assertEqual(len({q.text.casefold() for q in pool}),len(pool))
                self.assertTrue(all(q.mode==mode and -90<=q.lat<=90 and -180<=q.lon<=180
                                    for q in pool))
                self.assertTrue(all(q.answer for q in pool))

    def test_great_circle_handles_dateline_and_proximity_is_gradual(self):
        self.assertAlmostEqual(distance_km(0,179,0,-179),222.390,delta=2)
        self.assertAlmostEqual(distance_km(40,-105,40,-105),0,delta=.01)
        self.assertAlmostEqual(distance_km(90,0,-90,0),20015.1,delta=4)
        for mode in MODES:
            exact=score_guess(mode,0,0)[0]
            near=score_guess(mode,350,2)[0]
            far=score_guess(mode,3000,2)[0]
            slow=score_guess(mode,350,90)[0]
            self.assertTrue(0<far<near<exact<=100)
            self.assertLess(slow,near)
        self.assertLess(score_guess('country',0,0)[0],score_guess('dxcc',0,0)[0])

    def test_best_finished_run_not_cumulative_and_transmittable_v2(self):
        with tempfile.TemporaryDirectory() as d:
            store=SessionStore(Path(d)/'scores.db')
            clk=Clock()
            try:
                game=GeoChallenge(store,'AG7SU',clock=clk)
                self.assertEqual(game.start('dxcc')['rounds'],ROUNDS)
                self.assertEqual(len({q.text for q in game.questions}),ROUNDS)
                with self.assertRaises(ValueError):game.answer(100,0)
                with self.assertRaises(ValueError):game.answer(float('nan'),0)
                for i,q in enumerate(game.questions):
                    clk.advance(2)
                    answer=game.answer(q.lat,q.lon)
                    self.assertEqual(answer['feedback']['distance_km'],0)
                    self.assertGreater(answer['feedback']['points'],80)
                    with self.assertRaises(ValueError):game.answer(q.lat,q.lon)
                    game.next()
                self.assertEqual(game.phase,'finished')
                high=game.total
                self.assertTrue(game.saved)
                self.assertLessEqual(high,1000)
                leader=next(r for r in store.arcade_leaderboard() if r['game_id']==GAME_ID)
                self.assertEqual(leader['score'],high)
                self.assertEqual(leader['metrics']['mode'],'dxcc')
                self.assertEqual(leader['scoring_version'],2)
                # Complete a much worse game. Only the highest finished score
                # is advertised through v2 gossip (not the accumulated total).
                game.start('country')
                for _ in range(ROUNDS):
                    game.skip()
                    game.next()
                self.assertEqual(game.total,1)
                self.assertEqual(store.arcade_top_for('AG7SU'),[(GAME_ID,high)])
                entries,version=store.arcade_gossip_top_for('AG7SU')
                self.assertEqual(version,2)
                wire=encode_gossip('AG7SU','AG7SU',entries,version=2)
                self.assertEqual(decode_gossip(wire,'AG7SU',include_version=True),
                                 ('AG7SU',entries,2))
                # Abandoned runs must not change the personal best.
                game.start('prefix')
                game.answer(game.questions[0].lat,game.questions[0].lon)
                self.assertEqual(store.arcade_top_for('AG7SU'),[(GAME_ID,high)])
            finally:store.close()

    def test_finished_solo_best_gossips_without_turn_transmissions(self):
        from scripts.simulate_game_turn_airtime import SimulatedAir
        from radio_arcade.service import ArcadeService
        from radio_arcade.wire import Kind
        with tempfile.TemporaryDirectory() as d:
            air=SimulatedAir()
            a=ArcadeService('AG7SU',air.station(),SessionStore(Path(d)/'a.db'))
            b=ArcadeService('N0AAA',air.station(),SessionStore(Path(d)/'b.db'))
            clk=Clock()
            try:
                game=GeoChallenge(a.store,'AG7SU',clock=clk)
                game.start('country')
                for q in game.questions:
                    clk.advance(2)
                    game.answer(q.lat,q.lon)
                    game.next()
                self.assertFalse(air.sent)  # all solo answers are private/local
                best=game.total
                self.assertGreater(best,0)
                self.assertEqual(a.store.arcade_solo_bests_for('AG7SU'),[(GAME_ID,best)])
                self.assertTrue(a.send_score_gossip())
                self.assertEqual(len(air.sent),1)
                self.assertEqual(air.sent[0][0].kind,Kind.SCORE_GOSSIP)
                air.pump()
                entry=next(item for item in b.arcade_leaderboard()
                           if item['game_id']==GAME_ID and item['player']=='AG7SU')
                self.assertEqual(entry['score'],best)
                self.assertEqual(entry['source'],'gossip')
                # The claim cannot exceed a locally witnessed better best.
                self.assertEqual(a.store.arcade_top_for('AG7SU'),[(GAME_ID,best)])
            finally:a.close();b.close()

    def test_geography_best_rotates_without_repeating_on_other_origin_gossip(self):
        """Real completed quiz result survives own-score top-four and relay rotation.

        This specifically exercises the single-player annex, not just the
        normal four-score postcard or a hand-crafted solo marker.
        """
        from scripts.simulate_game_turn_airtime import SimulatedAir
        from radio_arcade.service import ArcadeService
        from radio_arcade.wire import Kind
        with tempfile.TemporaryDirectory() as d:
            air=SimulatedAir()
            sender=ArcadeService('AG7SU',air.station(),SessionStore(Path(d)/'sender.db'))
            receiver=ArcadeService('N0AAA',air.station(),SessionStore(Path(d)/'receiver.db'))
            try:
                clock=Clock()
                quiz=GeoChallenge(sender.store,'AG7SU',clock=clock)
                quiz.start('country')
                for target in quiz.questions:
                    clock.advance(1)
                    quiz.answer(target.lat,target.lon)
                    quiz.next()
                self.assertEqual(quiz.phase,'finished')
                best=quiz.total
                self.assertGreater(best,0)
                self.assertEqual(len(air.sent),0)  # Playing doesn't transmit.

                # Five *higher* multiplayer scores push game 19 below the
                # ordinary own-score postcard's top four.
                for game_id,points in zip((1,2,3,4,5),(999,998,997,996,995)):
                    sender.store.record_arcade_result(
                        'MULTI-%d'%game_id,game_id,{'AG7SU':1000},
                        performance={'AG7SU':{'score':points,'result':'win','solo':False}})
                self.assertNotIn(GAME_ID,[id for id,_ in sender.store.arcade_gossip_top_for(
                    'AG7SU',4)[0]])
                self.assertEqual(sender.store.arcade_solo_bests_for('AG7SU'),[(GAME_ID,best)])
                # An overheard other operator adds an additional rotating
                # relay origin. The solo annex must still be attributed to
                # this packet's sender, never to the relayed operator.
                sender.store.hear_arcade_scores('N0BBB',[(17,934)],version=2)
                seen_origins=set()
                for _ in range(6):
                    before=len(air.sent)
                    self.assertTrue(sender.send_score_gossip())
                    self.assertEqual(len(air.sent),before+1)
                    packet=air.sent[-1][0]
                    self.assertEqual(packet.kind,Kind.SCORE_GOSSIP)
                    origin,main,version,solo=decode_gossip(
                        packet.payload,packet.source,include_version=True,include_solo=True)
                    seen_origins.add(origin)
                    self.assertEqual(packet.source,'AG7SU')
                    if origin=='N0BBB':
                        self.assertEqual(solo,[])  # no repeated sender annex on a third-party relay
                        self.assertEqual(packet.payload[0],2)
                        self.assertEqual(main,[(17,934)])
                    elif origin=='AG7SU':
                        self.assertEqual(solo,[(GAME_ID,best)])
                        self.assertEqual(packet.payload[0],3)  # sender-owned solo annex
                        self.assertNotIn(GAME_ID,[game_id for game_id,_ in main])
                    air.pump()
                self.assertEqual(seen_origins,{'AG7SU','N0BBB'})
                claimed=[row for row in receiver.arcade_leaderboard(100)
                         if row['game_id']==GAME_ID]
                self.assertEqual([(r['player'],r['score'],r['source']) for r in claimed],
                                 [('AG7SU',best,'gossip')])
                self.assertNotIn(GAME_ID,[r['game_id'] for r in receiver.arcade_leaderboard(100)
                                          if r['player']=='N0BBB'])
            finally:
                sender.close()
                receiver.close()

    def test_skip_feedback_and_bad_state_transitions(self):
        with tempfile.TemporaryDirectory() as d:
            store=SessionStore(Path(d)/'scores.db')
            try:
                game=GeoChallenge(store,'AG7SU',clock=Clock())
                with self.assertRaises(ValueError):game.next()
                with self.assertRaises(ValueError):game.start('unknown')
                game.start('capital',rounds=1)
                view=game.skip()
                self.assertEqual(view['feedback']['points'],0)
                self.assertIsNone(view['feedback']['guess_lat'])
                self.assertEqual(game.next()['phase'],'finished')
                self.assertTrue(game.saved)
                self.assertEqual(game.total,1)
                with self.assertRaises(ValueError):game.skip()
            finally:store.close()

if __name__=='__main__':unittest.main()
