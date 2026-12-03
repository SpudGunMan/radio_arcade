"""Small rotating solo best attachments and callsign-preserving relays.

The game logic is strictly local: only a 1-byte game ID and 3-byte score
leave the station; no quiz questions, movements or player action history.
"""
from pathlib import Path
import tempfile
import unittest

from radio_arcade.score_gossip import encode_gossip, decode_gossip, MAX_GOSSIP_PAYLOAD
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind, decode, encode
from scripts.simulate_game_turn_airtime import SimulatedAir


def solo(store, player, game_id, points, *, game_session=None):
    # Same API/metrics format as Globus Geography, but no dependency on the
    # concurrently developed quiz/assets or Globus runtime.
    store.record_arcade_result(game_session or f'SOLO-{player}-{game_id}-{points}',
        game_id,{player:points},performance={player:{'score':points,'result':'solo',
                                                   'difficulty':'DXCC','detail':'10 questions'}})


class SoloBundleCodecTests(unittest.TestCase):
    def test_normal_gossip_stays_byte_identical(self):
        original=encode_gossip('AG7SU','AG7SU',[(1,725),(17,930)],version=2)
        self.assertEqual(original,bytes((2,0,2,1,0,2,213,17,0,3,162)))
        self.assertEqual(decode_gossip(original,'AG7SU',include_version=True,
                                       include_solo=True),
                         ('AG7SU',[(1,725),(17,930)],2,[]))

    def test_every_bundle_subject_is_explicit(self):
        sample=encode_gossip('N0AAA','AG7SU',[(1,550),(3,900)],version=2,
                             solo_entries=[(19,900),(20,600)])
        self.assertEqual(sample[0],3)
        self.assertEqual(len(sample),len(encode_gossip('N0AAA','AG7SU',[(1,550),(3,900)],version=2))+10)
        self.assertEqual(decode_gossip(sample,'AG7SU',include_version=True,
                                       include_solo=True),
                         ('N0AAA',[(1,550),(3,900)],2,[(19,900),(20,600)]))
        self.assertEqual(decode_gossip(sample,'AG7SU'),('N0AAA',[(1,550),(3,900)]))
        legacy=encode_gossip('N0AAA','AG7SU',[(1,2000)],version=1,
                             solo_entries=[(19,800)])
        self.assertEqual(decode_gossip(legacy,'AG7SU',include_version=True,
                                       include_solo=True),('N0AAA',[(1,2000)],1,[(19,800)]))

    def test_solo_only_and_malformed_packets(self):
        sample=encode_gossip('AG7SU','AG7SU',[],version=2,solo_entries=[(19,800)])
        self.assertEqual(decode_gossip(sample,'AG7SU',include_version=True,
                                       include_solo=True),('AG7SU',[],2,[(19,800)]))
        for bad in (sample[:-1],sample+b'\x00',sample[:4]+b'\x00'+sample[5:],
                    bytes((3,4))+sample[2:],bytes((3,2,0,0,0)),
                    bytes((3,2,0,0,2,19,0,1,50,19,0,1,51,1,20,0,1,1))):
            with self.subTest(bad=bad.hex()),self.assertRaises(ValueError):
                decode_gossip(bad,'AG7SU',include_version=True,include_solo=True)
        for extras in ([(19,1001)],[(19,55),(19,56)],[(0,100)]):
            with self.subTest(extras=extras),self.assertRaises(ValueError):
                encode_gossip('AG7SU','AG7SU',[(1,100)],version=2,solo_entries=extras)
        with self.assertRaises(ValueError):
            encode_gossip('AG7SU','AG7SU',[(19,500)],version=2,solo_entries=[(19,500)])
        with self.assertRaises(ValueError):
            encode_gossip('AG7SU','AG7SU',[],version=2,
                          solo_entries=[(i,500) for i in range(1,80)])


class SoloScoreGossipIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.air=SimulatedAir()
        self.nodes={call:ArcadeService(call,self.air.station(),
                          SessionStore(Path(self.tmp.name)/f'{call}.db'))
                    for call in ('AG7SU','N0AAA','N0BBB','N0LATE')}
        self.addCleanup(lambda: [node.close() for node in self.nodes.values()])

    def packet_and_pump(self, call='AG7SU'):
        node=self.nodes[call]
        self.air.sent.clear()
        self.assertTrue(node.send_score_gossip())
        self.assertEqual(len(self.air.sent),1)
        packet=self.air.sent[0][0]
        self.assertEqual(packet.kind,Kind.SCORE_GOSSIP)
        self.assertLessEqual(len(encode(packet)),240)
        self.air.pump()
        return decode_gossip(packet.payload,packet.source,
                             include_version=True,include_solo=True)

    def test_only_solo_game_sends_and_all_other_stations_learn(self):
        sender=self.nodes['AG7SU']
        solo(sender.store,'AG7SU',19,721)
        solo(sender.store,'AG7SU',20,602)
        payload=self.packet_and_pump()
        self.assertEqual(payload,('AG7SU',[],2,[(19,721)]))
        self.assertEqual(self.packet_and_pump(),('AG7SU',[],2,[(20,602)]))
        for name in ('N0AAA','N0BBB','N0LATE'):
            store=self.nodes[name].store
            self.assertEqual(store.arcade_top_for('AG7SU'),[(19,721),(20,602)])
            board=store.arcade_leaderboard()
            self.assertEqual([row['source'] for row in board],['gossip','gossip'])
        # A lower rerun cannot replace a personal best or change gossip.
        solo(sender.store,'AG7SU',19,400)
        self.assertEqual(self.packet_and_pump()[3],[(19,721)])
        # The next better run propagates on the game's next rotation slot.
        solo(sender.store,'AG7SU',19,900)
        self.assertEqual(self.packet_and_pump()[3],[(20,602)])
        self.assertEqual(self.packet_and_pump()[3],[(19,900)])
        self.assertEqual(self.nodes['N0BBB'].store.arcade_top_for('AG7SU'),[(19,900),(20,602)])

    def test_other_station_scores_relayed_while_senders_solo_rotates_without_repeats(self):
        sender=self.nodes['AG7SU']
        solo(sender.store,'AG7SU',19,830)
        solo(sender.store,'AG7SU',20,740)
        sender.store.record_arcade_result('MY-MP',1,{'AG7SU':1000},
            performance={'AG7SU':{'score':725,'result':'win','solo':False}})
        sender.store.hear_arcade_scores('N0AAA',[(3,600),(17,940)],version=2)
        sender.store.hear_arcade_scores('N0BBB',[(1,2000)],version=1)
        # Each sender-owned slot carries exactly one rotating solo. Rumors
        # have no solo annex and therefore use the shorter v1/v2 payload.
        records=[self.packet_and_pump() for _ in range(6)]
        self.assertEqual({item[0] for item in records},{'AG7SU','N0AAA','N0BBB'})
        self.assertEqual([item[3] for item in records],
                         [[(19,830)],[],[],[(20,740)],[],[]])
        self.assertEqual(next(item[2] for item in records if item[0]=='N0BBB'),1)
        self.assertEqual(next(item[1] for item in records if item[0]=='AG7SU'),[(1,725)])
        self.assertTrue(all(len(self.air.sent[0][0].payload)<=200 for _ in [0]))
        # Third-party rumor and our own solo results are independently merged.
        guest=self.nodes['N0LATE'].store
        self.assertEqual(guest.arcade_top_for('AG7SU'),[(19,830),(20,740),(1,725)])
        self.assertEqual(guest.arcade_top_for('N0AAA'),[(17,940),(3,600)])
        self.assertEqual(guest.arcade_top_for('N0BBB'),[(1,2000)])
        self.assertEqual(guest.arcade_leaderboard()[0]['scoring_version'],2)
        # A rumor about someone else's solo score cannot be re-sent as *ours*.
        self.assertEqual(sender.store.arcade_solo_bests_for('N0AAA'),[])

    def test_solo_from_single_player_session_is_detected(self):
        from radio_arcade.score_gossip import arcade_performance
        sender=self.nodes['AG7SU']
        result={'game_id':18,'status':'finished','players':['AG7SU'],'revision':15,
                'view':{'kind':'wayfarer','winner':'AG7SU'}}
        record=arcade_performance(result)['AG7SU']
        self.assertTrue(record['solo'])
        sender.store.record_arcade_result('WAYFARER-SOLO',18,{'AG7SU':1000},
            performance={'AG7SU':record})
        self.assertEqual(self.packet_and_pump()[3],[(18,record['score'])])

    def test_large_future_solo_catalog_rotates_with_packet_budget(self):
        sender=self.nodes['AG7SU']
        for game_id in range(19,79):
            solo(sender.store,'AG7SU',game_id,game_id+100)
        accumulated={}
        sizes=[]
        for _ in range(60):
            _,main,version,solo_scores=self.packet_and_pump()
            self.assertEqual(main,[])
            self.assertEqual(version,2)
            self.assertEqual(len(solo_scores),1)
            self.assertNotIn(solo_scores[0][0],accumulated)
            sizes.append(len(self.air.sent[0][0].payload))
            self.assertLessEqual(sizes[-1],MAX_GOSSIP_PAYLOAD)
            accumulated.update(solo_scores)
        self.assertEqual(accumulated,{gid:gid+100 for gid in range(19,79)})
        self.assertTrue(all(size==9 for size in sizes))
        # An entire cycle completes before the first game repeats.
        self.assertEqual(self.packet_and_pump()[3],[(19,119)])
        late=self.nodes['N0LATE'].store.arcade_top_for('AG7SU',limit=60)
        # Individual postcard limit stays four; the persistent received ledger
        # and leaderboard both retain all 60 game bests.
        self.assertEqual(len([r for r in self.nodes['N0LATE'].store.arcade_leaderboard(100)
                              if r['player']=='AG7SU' and r['scoring_version']==2]),60)


if __name__=='__main__':unittest.main()
