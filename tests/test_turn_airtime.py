"""Off-air Radio Arcade move-burst and lost-COMMIT regression tests."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from radio_arcade.games import poker_tournament as bet
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind, Packet, decode, encode, encode_action
from scripts.simulate_game_turn_airtime import SimulatedAir, scenario


class DeltaTurnTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.air = SimulatedAir()
        self.host = ArcadeService("N00AA",self.air.station(),
                                  SessionStore(Path(self.tmp.name)/"host.db"))
        self.guest = ArcadeService("N01AA",self.air.station(),
                                   SessionStore(Path(self.tmp.name)/"guest.db"))
        self.addCleanup(self.host.close)
        self.addCleanup(self.guest.close)
        self.sid = self.host.create_game("poker",peer=self.guest.callsign,
                  options={"variant":"holdem","hands":5})
        self.air.pump()
        self.guest.accept_invite(self.sid)
        self.air.pump()
        if self.host.session(self.sid)["status"]=="lobby":
            self.host.start_game(self.sid)
            self.air.pump()
        self.air.sent.clear()
        self.host.legal_action(self.sid,bytes([bet.CHECK_CALL]))
        self.air.pump()
        self.air.sent.clear()

    def test_remote_action_is_one_delta_plus_commit_and_commit_ack(self):
        self.guest.legal_action(self.sid,bytes([bet.CHECK_CALL]))
        self.air.pump()
        actions=[packet for packet,raw,short in self.air.sent]
        self.assertEqual([p.kind for p in actions],
                         [Kind.ACTION,Kind.COMMIT,Kind.ACK])
        self.assertEqual(actions[-1].revision,Kind.COMMIT)
        self.assertEqual([len(short) for _,raw,short in self.air.sent],[14,15,14])
        self.assertEqual(self.guest.session(self.sid)["pending_action"],None)
        self.assertEqual(self.host.session(self.sid)["state"],
                         self.guest.session(self.sid)["state"])
        self.assertEqual(self.host.session(self.sid)["view"]["poker"]["board_count"],3)
        self.assertFalse(any(packet.kind==Kind.SNAPSHOT for packet,raw,short in self.air.sent))

    def test_lost_commit_action_retry_replays_small_commit_not_snapshot(self):
        lost=[]
        original=self.guest.transport.on_frame
        def drop_commit(frame):
            if decode(frame).kind==Kind.COMMIT:
                lost.append(frame)
                return
            original(frame)
        self.guest.transport.on_frame=drop_commit
        self.guest.legal_action(self.sid,bytes([bet.CHECK_CALL]))
        self.air.pump()
        self.guest.transport.on_frame=original
        self.assertEqual(len(lost),1)
        self.assertIsNotNone(self.guest.session(self.sid)["pending_action"])
        action_frame=next(raw for packet,raw,short in self.air.sent
                          if packet.kind==Kind.ACTION)
        self.air.sent.clear()
        # Retry the exact same pending action after the first COMMIT was lost.
        self.host.receive_frame(action_frame)
        self.air.pump()
        # The coordinator already has a queued reliable COMMIT; a repeated
        # ACTION must not stack more immediate TX into Ragtime's slow queue.
        self.assertEqual(self.air.sent,[])
        self.assertEqual(self.host.store.count_outgoing(self.sid,int(Kind.COMMIT),2),1)
        self.host.store.resume_outgoing(self.guest.callsign)
        for item in self.host.store.due_outgoing(target=self.guest.callsign):
            self.host._transmit(item["frame"])
        self.air.pump()
        self.assertEqual([packet.kind for packet,raw,short in self.air.sent],
                         [Kind.COMMIT,Kind.ACK])
        self.assertFalse(any(packet.kind==Kind.SNAPSHOT for packet,raw,short in self.air.sent))
        self.assertIsNone(self.guest.session(self.sid)["pending_action"])
        self.assertEqual(self.host.session(self.sid)["state"],
                         self.guest.session(self.sid)["state"])

    def test_wrong_stale_action_still_gets_full_recovery(self):
        self.guest.legal_action(self.sid,bytes([bet.CHECK_CALL]))
        self.air.pump()
        self.air.sent.clear()
        sid=int(self.sid,16)
        p=Packet(16,Kind.ACTION,sid,2,1,self.guest.callsign,self.host.callsign,
                 encode_action(self.guest.callsign,bytes([bet.FOLD])))
        self.host.receive_frame(encode(p))
        self.air.pump()
        self.assertTrue(any(packet.kind==Kind.SNAPSHOT for packet,raw,short in self.air.sent))
        self.assertEqual(self.host.session(self.sid)["state"],
                         self.guest.session(self.sid)["state"])

    def test_finished_table_still_replays_last_commit_after_loss(self):
        self.guest.legal_action(self.sid,bytes([bet.CHECK_CALL]))
        self.air.pump()
        self.air.sent.clear()
        # Simulate a completed game retaining its last committed action;
        # old code ignored all action retries once status became finished.
        self.host._sessions[self.sid]["status"]="finished"
        p=Packet(16,Kind.ACTION,int(self.sid,16),2,1,
                 self.guest.callsign,self.host.callsign,
                 encode_action(self.guest.callsign,bytes([bet.CHECK_CALL])))
        self.host.receive_frame(encode(p))
        self.air.pump()
        self.assertTrue(any(packet.kind==Kind.COMMIT for packet,raw,short in self.air.sent))
        self.assertFalse(any(packet.kind==Kind.SNAPSHOT for packet,raw,short in self.air.sent))


class SimulatedGameTest(unittest.TestCase):
    def test_variants_complete_without_per_turn_snapshots(self):
        for kind,n in (("holdem",2),("omaha",2),("draw",2),("uno",2),("uno",4)):
            with self.subTest(kind=kind,seats=n):
                row=scenario(kind,n,limit=180)
                self.assertTrue(row["finished"])
                self.assertGreater(len(row["moves"]),0)
                self.assertTrue(all(any(packet.kind==Kind.COMMIT for packet,raw,short in move["packets"])
                                    for move in row["moves"]))
                self.assertFalse(any(packet.kind in (Kind.START,Kind.SNAPSHOT)
                                     for move in row["moves"] for packet,raw,short in move["packets"]))

    def test_world_conquest_many_individual_actions(self):
        with patch("radio_arcade.games.world_conquest.randbits",return_value=42):
            row=scenario("world-conquest",2,limit=30)
        self.assertEqual(len(row["moves"]),30)
        self.assertTrue(all(any(packet.kind==Kind.COMMIT
                                for packet,raw,short in move["packets"])
                            for move in row["moves"]))


if __name__=="__main__":
    unittest.main()
