"""Deterministic per-game, best-run Arcade Points and compatible rumor formats."""
import tempfile
import unittest
from pathlib import Path
from radio_arcade.score_gossip import arcade_performance,encode_gossip,decode_gossip
from radio_arcade.store import SessionStore


def endgame(*,game=1,revision=5,win='AG7SU',rounds=None,regions=0,armies=0):
    view={'kind':'world-conquest' if game==17 else 'tic-tac-toe','winner':win}
    if game==17:
        view.update(round=rounds, scores=[{'name':'AG7SU','regions':regions,'armies':armies},
                                           {'name':'N0AAA','regions':42-regions,'armies':20}],
                    regions=[{'owner':0 if i<regions else 1,'continent':i//7} for i in range(42)])
    return {'game_id':game,'status':'finished','players':['AG7SU','N0AAA'],
            'revision':revision,'view':view}

class ArcadePerformanceTests(unittest.TestCase):
    def test_faster_victory_is_better_and_loser_still_has_points(self):
        fast=arcade_performance(endgame(revision=5))
        slow=arcade_performance(endgame(revision=18))
        self.assertGreater(fast['AG7SU']['score'],slow['AG7SU']['score'])
        self.assertGreater(fast['AG7SU']['pace'],slow['AG7SU']['pace'])
        self.assertGreater(fast['AG7SU']['score'],fast['N0AAA']['score'])
        self.assertGreater(fast['N0AAA']['score'],0)
        self.assertLessEqual(fast['AG7SU']['score'],1000)
        self.assertEqual(fast,arcade_performance(endgame(revision=5)))

    def test_world_domination_and_army_efficiency_are_visible_metrics(self):
        strong=arcade_performance(endgame(game=17,rounds=7,regions=40,armies=90))
        weak=arcade_performance(endgame(game=17,rounds=18,regions=30,armies=12))
        self.assertGreater(strong['AG7SU']['score'],weak['AG7SU']['score'])
        self.assertGreater(strong['AG7SU']['technique'],weak['AG7SU']['technique'])
        self.assertIn('regions',strong['AG7SU']['detail'])
        self.assertEqual(strong['AG7SU']['turns'],7)

    def test_world_performance_accounts_for_incremental_move_count(self):
        few=arcade_performance(endgame(game=17,rounds=4,revision=16,regions=28,armies=90))
        many=arcade_performance(endgame(game=17,rounds=4,revision=120,regions=28,armies=90))
        self.assertGreater(few['AG7SU']['score'],many['AG7SU']['score'])
        self.assertGreater(few['AG7SU']['pace'],many['AG7SU']['pace'])
        self.assertEqual(few['AG7SU']['actions'],16)
        self.assertEqual(many['AG7SU']['rounds'],4)
        self.assertEqual(many['AG7SU']['turns'],15)

    def test_personal_best_not_farmed_by_repeats_and_legacy_kept_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=SessionStore(Path(tmp)/'score.db')
            try:
                fast=arcade_performance(endgame(revision=5))
                slow=arcade_performance(endgame(revision=18))
                self.assertEqual(db.record_arcade_result('fast',1,{'AG7SU':1000},performance=fast),1)
                self.assertEqual(db.record_arcade_result('slow',1,{'AG7SU':1000},performance=slow),1)
                self.assertEqual(db.record_arcade_result('slow',1,{'AG7SU':1000},performance=slow),0)
                self.assertEqual(db.arcade_top_for('AG7SU'),[(1,fast['AG7SU']['score'])])
                self.assertEqual(db.arcade_leaderboard()[0]['scoring_version'],2)
                self.assertEqual(db.arcade_leaderboard()[0]['metrics']['turns'],5)
                career=db.db.execute('SELECT score FROM arcade_high_scores').fetchone()[0]
                self.assertEqual(career,2000)
                db.close()
                db=SessionStore(Path(tmp)/'score.db')
                self.assertEqual(db.arcade_top_for('AG7SU'),[(1,fast['AG7SU']['score'])])
            finally:db.close()

    def test_same_compact_postcard_size_with_scoring_version(self):
        best=[(1,725),(3,690),(17,990),(18,610)]
        card=encode_gossip('AG7SU','AG7SU',best,version=2)
        self.assertEqual(len(card),19)
        self.assertEqual(card[0],2)
        self.assertEqual(decode_gossip(card,'AG7SU',include_version=True),('AG7SU',best,2))
        old=encode_gossip('AG7SU','AG7SU',[(1,3333)],version=1)
        self.assertEqual(decode_gossip(old,'AG7SU',include_version=True),('AG7SU',[(1,3333)],1))
        with self.assertRaises(ValueError):
            encode_gossip('AG7SU','AG7SU',[(1,1001)],version=2)
        with tempfile.TemporaryDirectory() as tmp:
            db=SessionStore(Path(tmp)/'score.db')
            try:
                self.assertEqual(db.hear_arcade_scores('N0AAA',best,version=2),4)
                self.assertEqual(db.arcade_top_for('N0AAA'),sorted(best,key=lambda x:-x[1]))
                self.assertEqual(db.hear_arcade_scores('N0AAA',[(1,100)],version=2),0)
                self.assertEqual(db.hear_arcade_scores('N0AAA',[(1,99999)],version=1),1)
                self.assertEqual(db.arcade_top_for('N0AAA'),sorted(best,key=lambda x:-x[1]))
                self.assertEqual(db.arcade_leaderboard()[0]['scoring_version'],2)
            finally:db.close()

if __name__=='__main__':unittest.main()
