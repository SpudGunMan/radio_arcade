"""Compact per-callsign/per-game gossip rotation and real two-hop relaying."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radio_arcade.score_gossip import decode_gossip, MAX_GOSSIP_PAYLOAD
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind
from scripts.simulate_game_turn_airtime import SimulatedAir


def save_solo(store, call, game_id, score):
    store.record_arcade_result(f'SOLO-{call}-{game_id}-{score}', game_id, {call:score},
        performance={call:{'score':score,'solo':True,'result':'solo'}})


class GossipRotationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.air=SimulatedAir()
        self.nodes={call:self.new_node(call) for call in ('AG7SU','N0AAA','N0BBB')}

    def new_node(self,call):
        node=ArcadeService(call,self.air.station(),
            SessionStore(Path(self.tmp.name)/f'{call}.sqlite'))
        self.addCleanup(node.close)
        return node

    def postcard(self,call='AG7SU'):
        node=self.nodes[call]
        before=len(self.air.sent)
        self.assertTrue(node.send_score_gossip())
        self.assertEqual(len(self.air.sent),before+1)  # never extra RF
        packet=self.air.sent[-1][0]
        self.assertEqual(packet.kind,Kind.SCORE_GOSSIP)
        self.assertLessEqual(len(packet.payload),MAX_GOSSIP_PAYLOAD)
        decoded=decode_gossip(packet.payload,packet.source,
                              include_version=True,include_solo=True)
        self.air.pump()
        return packet,decoded

    def test_per_origin_all_games_rotate_without_repeating_before_wrap(self):
        sender=self.nodes['AG7SU']
        # The Geography personal best is deliberately much lower than the
        # third party's other four wins. Top-three gossip would bury it.
        originals=[(1,980),(3,950),(17,920),(18,700),(19,150),(20,130)]
        sender.store.hear_arcade_scores('N0AAA',originals,version=2)
        observed=[]
        sizes=[]
        for expected in ([ (1,980),(3,950) ], [ (17,920),(18,700) ],
                         [ (19,150),(20,130) ]):
            packet,(origin,entries,version,solo)=self.postcard()
            self.assertEqual((origin,entries,version,solo),('N0AAA',expected,2,[]))
            observed.extend(entries)
            sizes.append(len(packet.payload))
        self.assertEqual(observed,originals)
        self.assertTrue(all(size<=20 for size in sizes),sizes)
        # Only after all six entries have been sent may games repeat.
        self.assertEqual(self.postcard()[1][1],originals[:2])
        recipient=self.nodes['N0BBB'].store
        self.assertEqual(recipient.arcade_top_for('N0AAA',limit=4),originals[:4])
        scores={(r['player'],r['game_id']):r['score'] for r in recipient.arcade_leaderboard(100)}
        self.assertEqual(scores[('N0AAA',19)],150)
        self.assertEqual(scores[('N0AAA',20)],130)
        self.assertFalse(any(r['player']=='AG7SU' for r in recipient.arcade_leaderboard()))

    def test_two_hop_relay_reaches_station_that_never_heard_origin(self):
        sender=self.nodes['AG7SU']
        original=[(1,995),(3,990),(17,945),(18,540),(19,171),(20,125)]
        sender.store.hear_arcade_scores('N0AAA',original,version=2)
        for _ in range(3):
            self.postcard()
        relay=self.nodes['N0BBB']
        self.assertEqual(relay.store.arcade_gossip_all_for('N0AAA')[0],original)
        new=self.new_node('N0NEW')  # joins only after the first-hop traffic
        self.assertEqual(new.store.arcade_leaderboard(),[])
        before=len(self.air.sent)
        for expected in (original[:2],original[2:4],original[4:]):
            packet,(origin,entries,version,annex)=self.postcard('N0BBB')
            self.assertEqual((origin,entries,version,annex),('N0AAA',expected,2,[]))
            self.assertLessEqual(len(packet.payload),20)
        self.assertEqual(len(self.air.sent),before+3)
        heard={(r['player'],r['game_id']):r['score'] for r in new.store.arcade_leaderboard(100)}
        self.assertEqual(heard,{('N0AAA',game):score for game,score in original})
        self.assertEqual(new.store.arcade_solo_challenges('N0NEW',solo_game_ids={19,20})[0]
                         ['heard_best']['player'],'N0AAA')
        self.assertEqual(relay.store.arcade_solo_bests_for('N0AAA'),[])
        self.assertFalse(any(k[0]=='N0BBB' for k in heard))

    def test_rotates_callsigns_and_solo_annex_independently(self):
        sender=self.nodes['AG7SU']
        save_solo(sender.store,'AG7SU',19,750)
        save_solo(sender.store,'AG7SU',20,680)
        save_solo(sender.store,'AG7SU',21,510)
        sender.store.record_arcade_result('OWN-MP',1,{'AG7SU':1000},
            performance={'AG7SU':{'score':800,'solo':False,'result':'win'}})
        a=[(1,990),(3,950),(17,930),(18,800),(19,180)]
        b=[(2,750),(5,660),(9,550)]
        sender.store.hear_arcade_scores('N0AAA',a,version=2)
        sender.store.hear_arcade_scores('N0BBB',b,version=2)
        packets=[self.postcard()[1] for _ in range(9)]
        self.assertEqual([p[0] for p in packets],
                         ['AG7SU','N0AAA','N0BBB']*3)
        self.assertEqual([p[3] for p in packets],
                         [[(19,750)],[],[],[(20,680)],[],[],[(21,510)],[],[]])
        self.assertEqual([p[1] for p in packets[1::3]],
                         [a[:2],a[2:4],a[4:]])
        self.assertEqual([p[1] for p in packets[2::3]],
                         [b[:2],b[2:],b[:2]])
        self.assertTrue(all(len(p[1])<=2 and len(p[3])<=1 for p in packets))
        # The next local-origin postcard restarts the solo loop only now.
        self.assertEqual(self.postcard()[1][3],[(19,750)])
        late=self.nodes['N0AAA'].store
        self.assertEqual(late.arcade_top_for('AG7SU',limit=4),
                         [(1,800),(19,750),(20,680),(21,510)])

    def test_rotation_cursor_survives_restart_and_new_scores(self):
        sender=self.nodes['AG7SU']
        scores=[(1,999),(3,850),(17,750),(18,650),(19,120)]
        sender.store.hear_arcade_scores('N0AAA',scores,version=2)
        self.assertEqual(self.postcard()[1][1],scores[:2])
        self.assertEqual(sender.store.load_arcade_gossip_rotation()[2]['N0AAA'],2)
        sender.close()
        replacement=self.new_node('AG7SU')
        self.nodes['AG7SU']=replacement
        self.assertEqual(replacement._gossip_next_index,1)
        self.assertEqual(self.postcard()[1][1],scores[2:4])
        replacement.close()
        self.nodes['AG7SU']=self.new_node('AG7SU')
        self.assertEqual(self.postcard()[1][1],scores[4:])
        self.assertEqual(self.postcard()[1][1],scores[:2])

    def test_blocked_gossip_does_not_consume_rotation_positions(self):
        sender=self.nodes['AG7SU']
        save_solo(sender.store,'AG7SU',19,700)
        save_solo(sender.store,'AG7SU',20,550)
        sender.store.hear_arcade_scores('N0AAA',[(1,990),(3,900),(19,210)],version=2)
        first=self.postcard()[1]
        self.assertEqual(first[3],[(19,700)])
        before=(sender._gossip_next_index,sender._gossip_solo_offset,
                dict(sender._gossip_main_offsets),len(self.air.sent))
        with patch.object(sender,'_gossip_transport_idle',return_value=False):
            self.assertFalse(sender.send_score_gossip())
        self.assertEqual(before,(sender._gossip_next_index,sender._gossip_solo_offset,
                                 dict(sender._gossip_main_offsets),len(self.air.sent)))
        self.assertEqual(self.postcard()[1][1],[(1,990),(3,900)])
        self.assertEqual(self.postcard()[1][3],[(20,550)])
        self.assertEqual(self.postcard()[1][1],[(19,210)])
        self.assertEqual(self.postcard()[1][3],[(19,700)])

    def test_manual_postcard_reports_empty_and_failed_transport_without_advancing(self):
        sender=self.nodes['AG7SU']
        with self.assertRaisesRegex(ValueError,"No local or heard game scores"):
            sender.send_score_gossip(explain=True)
        save_solo(sender.store,'AG7SU',19,700)
        before=sender.store.load_arcade_gossip_rotation()
        with patch.object(sender.transport,"send",side_effect=OSError("modem offline")):
            self.assertFalse(sender.send_score_gossip())
            with self.assertRaisesRegex(ValueError,"Data2G did not accept"):
                sender.send_score_gossip(explain=True)
        self.assertEqual(sender.store.load_arcade_gossip_rotation(),before)
        self.assertEqual(self.postcard()[1][3],[(19,700)])

    def test_manual_postcard_reports_pending_lobby(self):
        sender=self.nodes['AG7SU']
        save_solo(sender.store,'AG7SU',19,700)
        sender.create_game("tic-tac-toe")
        before=len(self.air.sent)
        with self.assertRaisesRegex(ValueError,"lobby or invitation"):
            sender.send_score_gossip(explain=True)
        self.assertEqual(len(self.air.sent),before)

    def test_legacy_scores_rotate_as_legacy_without_version_laundering(self):
        sender=self.nodes['AG7SU']
        original=[(1,30000),(3,25000),(5,20000),(17,15000),(18,5000)]
        sender.store.hear_arcade_scores('N0AAA',original,version=1)
        for expected in (original[:2],original[2:4],original[4:]):
            _,(origin,entries,version,solo)=self.postcard()
            self.assertEqual((origin,entries,version,solo),('N0AAA',expected,1,[]))
        self.assertEqual(self.nodes['N0BBB'].store.arcade_top_for('N0AAA'),original[:4])
        self.assertEqual(self.nodes['N0BBB'].store.arcade_leaderboard()[0]['scoring_version'],1)


if __name__=='__main__':unittest.main()
