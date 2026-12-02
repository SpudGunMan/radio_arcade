"""Off-air tests for short Ragtime game traffic.

All radio events are through FakeRagtime. These tests never key Data2G.
"""
from __future__ import annotations

import tempfile
import unittest

from radio_arcade.ragtime_short import (
    MAGIC, compact_game_packet, expand_game_packet,
)
from radio_arcade.wire import (
    Packet, Kind, encode, encode_action, encode_roster_state, encode_snapshot,
)
from radio_arcade.games.tictactoe import TicTacToeGame

try:
    from ragtime_plugin import Plugin, FakeRagtime, pair, pump
    from radio_arcade.ragtime_integration import RagtimeArcade
except ImportError:
    Plugin = None


class ShortCodecTests(unittest.TestCase):
    def setUp(self):
        self.sid = 0x1234567890ABCDEF
        game = TicTacToeGame()
        self.state = game.encode_state(game.new_state(("AG7SU", "K7ABC")))

    def make(self, kind, *, payload=b"", sequence=0, revision=0,
             source="AG7SU", recipient="K7ABC", flags=0):
        return Packet(1, kind, self.sid, sequence, revision, source,
                      recipient, payload, flags)

    def test_lossless_control_and_state_roundtrip(self):
        packets = [
            self.make(Kind.INVITE),
            self.make(Kind.ACCEPT, source="K7ABC", recipient="AG7SU"),
            self.make(Kind.CANCEL_INVITE),
            self.make(Kind.JOIN_REQUEST),
            self.make(Kind.START, payload=encode_roster_state(
                ("AG7SU", "K7ABC"), self.state)),
            self.make(Kind.SNAPSHOT, payload=encode_snapshot(
                ("AG7SU", "K7ABC"), self.state), sequence=17, revision=16),
            self.make(Kind.COMMIT, payload=encode_action("K7ABC", b"\x04"),
                      sequence=2, revision=1),
            self.make(Kind.ACTION, payload=encode_action("K7ABC", b"\x03"),
                      source="K7ABC", recipient="AG7SU", sequence=1),
            self.make(Kind.ACK, sequence=2, revision=Kind.COMMIT),
            self.make(Kind.HOST_ROSTER, recipient="*",
                      payload=b"\x02\x05AG7SU\x05K7ABC"),
        ]
        for packet in packets:
            short = compact_game_packet(packet)
            self.assertIsNotNone(short, packet.kind)
            self.assertLess(len(short), len(encode(packet)), packet.kind)
            self.assertEqual(short[0], MAGIC)
            self.assertEqual(expand_game_packet(short, sender=packet.source,
                                               recipient=packet.destination), packet)
        self.assertEqual(len(compact_game_packet(packets[0])), 12)
        self.assertEqual(len(compact_game_packet(packets[4])), 13)
        self.assertEqual(len(compact_game_packet(packets[5])), 23)

    def test_single_codeword_turn_actions_and_responses(self):
        turns = [
            self.make(Kind.ACTION, source="K7ABC", recipient="AG7SU",
                      payload=encode_action("K7ABC", b"\x04"),
                      sequence=1, revision=0),
            self.make(Kind.COMMIT, payload=encode_action("AG7SU", b"\x03"),
                      sequence=1, revision=1),
            self.make(Kind.COMMIT, payload=encode_action("K7ABC", b"\x04"),
                      sequence=2, revision=2),
            self.make(Kind.ACK, source="K7ABC", recipient="AG7SU",
                      sequence=2, revision=Kind.COMMIT),
        ]
        for record in turns:
            wire = compact_game_packet(record)
            self.assertEqual(wire[:2], bytes((MAGIC, 3)))
            self.assertLessEqual(len(wire), 15)
            self.assertEqual(expand_game_packet(
                wire, sender=record.source, recipient=record.destination), record)
        self.assertEqual(len(compact_game_packet(turns[0])), 14)
        self.assertEqual(len(compact_game_packet(turns[2])), 15)
        self.assertEqual(len(compact_game_packet(turns[3])), 14)
        # Correctly falls back to the larger representation for older games
        # and when 8-bit turn numbering cannot represent the original.
        over = self.make(Kind.COMMIT, sequence=256, revision=256,
                         payload=encode_action("AG7SU", b"\x04"))
        self.assertEqual(compact_game_packet(over)[1], 1)
        empty = self.make(Kind.COMMIT, sequence=1, revision=1,
                          payload=encode_action("AG7SU", b""))
        self.assertEqual(compact_game_packet(empty)[1], 1)
        for sample in (
            compact_game_packet(turns[0])[:12],
            compact_game_packet(turns[0])[:13],
            compact_game_packet(turns[2])[:14],
            bytes((MAGIC, 3, Kind.ACK, 1)) + self.sid.to_bytes(8, "big") + b"\x02\x0f",
            bytes((MAGIC, 3, Kind.COMMIT, 1)) + self.sid.to_bytes(8, "big") + b"\x02\x02\x04",
        ):
            with self.assertRaises(ValueError):
                expand_game_packet(sample, sender="AG7SU", recipient="K7ABC")

    def test_complex_and_nonduet_frames_fallback_safely(self):
        game = TicTacToeGame()
        state = self.state
        hosted = self.make(Kind.START, recipient="*",
                           payload=encode_roster_state(("AG7SU", "K7ABC"), state))
        short = compact_game_packet(hosted)
        self.assertEqual(expand_game_packet(short, sender="AG7SU",
                                            recipient="*"), hosted)
        unrelated_roster = self.make(
            Kind.SNAPSHOT, recipient="W7OBS",
            payload=encode_snapshot(("AG7SU", "K7ABC"), state))
        short = compact_game_packet(unrelated_roster)
        self.assertEqual(expand_game_packet(short, sender="AG7SU",
                                            recipient="W7OBS"), unrelated_roster)
        self.assertIsNone(compact_game_packet(self.make(Kind.STATION_ID)))
        self.assertIsNone(compact_game_packet(self.make(Kind.ROLL_CALL)))
        self.assertIsNone(compact_game_packet(self.make(Kind.INVITE, sequence=1)))

    def test_rejects_corruption_version_mismatch_and_unattributed_state(self):
        invite = compact_game_packet(self.make(Kind.INVITE))
        start = compact_game_packet(self.make(
            Kind.START, payload=encode_roster_state(("AG7SU", "K7ABC"), self.state)))
        snap = compact_game_packet(self.make(
            Kind.SNAPSHOT, payload=encode_snapshot(("AG7SU", "K7ABC"), self.state)))
        invalid = [
            b"", b"\xfb", invite[:-1], invite + b"\x00",
            bytes((MAGIC, 9)) + invite[2:],
            bytes((MAGIC, 1, 99)) + invite[3:],
            bytes((MAGIC, 1, 1, 0)) + invite[4:],
            bytes((MAGIC, 2)) + invite[2:],
            snap[:-1], snap[:-3], start[:12],
        ]
        for raw in invalid:
            with self.assertRaises(ValueError, msg=raw.hex()):
                expand_game_packet(raw, sender="AG7SU", recipient="K7ABC")
        for frame in (invite, start, snap):
            for call, to in (("", "K7ABC"), ("AG7SU", ""), ("AG7SU", "AG7SU"),
                             ("AG7SU", "*")):
                with self.assertRaises(ValueError, msg=(frame.hex(), call, to)):
                    expand_game_packet(frame, sender=call, recipient=to)


@unittest.skipUnless(Plugin is not None, "Ragtime fake SDK unavailable")
class ShortTwoStationTests(unittest.TestCase):
    def setUp(self):
        self.a_dir = tempfile.TemporaryDirectory()
        self.b_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.a_dir.cleanup)
        self.addCleanup(self.b_dir.cleanup)
        self.a = FakeRagtime(call="AG7SU", app=1, room_broadcast=225)
        self.b = FakeRagtime(call="K7ABC", app=1, room_broadcast=225)
        self.pa = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        self.pb = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        self.ra = RagtimeArcade(self.pa, data_dir=self.a_dir.name, enable_web=False)
        self.rb = RagtimeArcade(self.pb, data_dir=self.b_dir.name, enable_web=False)
        self.a.attach(self.pa)
        self.b.attach(self.pb)
        pair(self.a, self.b)
        pump(self.a, self.b)
        self.addCleanup(self.stop)

    def stop(self):
        self.pa.stop()
        self.pb.stop()
        pump(self.a, self.b)

    def test_compact_invite_accept_start_move_and_snapshot(self):
        sid = self.ra.engine.create_game("tic-tac-toe", peer="K7ABC")
        pump(self.a, self.b)
        invite = self.a.sent[0]
        self.assertTrue(invite.start)
        self.assertEqual(len(invite.data), 12)
        self.assertEqual(invite.to, "K7ABC")
        self.assertEqual(self.rb.engine.session(sid)["status"], "invited")
        self.rb.engine.accept_invite(sid)
        pump(self.a, self.b)
        self.assertTrue(any(x.data[0] == MAGIC and x.data[2] == Kind.ACCEPT
                            and len(x.data) == 12 for x in self.b.sent))
        self.assertTrue(any(x.data[0] == MAGIC and x.data[2] == Kind.START
                            and len(x.data) == 13 for x in self.a.sent))
        self.assertEqual(self.ra.engine.session(sid)["status"], "active")
        self.assertEqual(self.rb.engine.session(sid)["status"], "active")
        self.ra.engine.legal_action(sid, b"\x04")
        pump(self.a, self.b)
        self.assertEqual(self.ra.engine.session(sid)["revision"], 1)
        self.assertEqual(self.rb.engine.session(sid)["revision"], 1)
        self.assertTrue(any(x.data[0] == MAGIC and x.data[2] == Kind.COMMIT
                            and x.data[1] == 3 and len(x.data) <= 15
                            for x in self.a.sent))
        self.rb.engine.request_sync(sid)
        pump(self.a, self.b)
        self.assertTrue(any(x.data[0] == MAGIC and x.data[2] == Kind.SNAPSHOT
                            and x.data[1] == 2 for x in self.a.sent))
        self.assertEqual(self.rb.engine.session(sid)["revision"], 1)

    def test_legacy_full_envelopes_reach_modern_receiver_and_persist(self):
        self.ra.set_legacy_game_wire(True)
        sid = self.ra.engine.create_game("tic-tac-toe", peer="K7ABC")
        pump(self.a, self.b)
        packet = self.a.sent[0].data
        self.assertEqual(packet[0], 1)   # original versioned full envelope
        self.assertEqual(len(packet), 27)
        self.assertEqual(self.rb.engine.session(sid)["status"], "invited")
        self.assertTrue(self.ra._legacy_wire_path.exists())
        self.assertTrue(self.ra._legacy_wire_path.read_text().strip() == "true")
        self.assertFalse(self.ra.transport.compact_game_frames)
        self.ra.set_legacy_game_wire(False)
        self.assertTrue(self.ra.transport.compact_game_frames)
        self.assertEqual(self.ra._legacy_wire_path.read_text().strip(), "false")

    def test_legacy_setting_exposed_in_native_match_view(self):
        self.a.control("arcade", "actions", "find")
        pump(self.a, self.b)
        checks = [x for x in self.a.tabs["arcade"]["side"]
                  if x.get("id") == "legacy-game-wire"]
        self.assertEqual(len(checks), 1)
        self.assertFalse(checks[0]["checked"])
        self.a.control("arcade", "legacy-game-wire", True)
        pump(self.a, self.b)
        self.assertTrue(self.ra.legacy_game_wire)
        self.assertFalse(self.ra.transport.compact_game_frames)

    def test_short_invite_and_start_are_spectatable_without_any_rf(self):
        import tempfile
        observer_dir = tempfile.TemporaryDirectory()
        self.addCleanup(observer_dir.cleanup)
        c = FakeRagtime(call="W7OBS", app=1)
        pc = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        rc = RagtimeArcade(pc, data_dir=observer_dir.name, enable_web=False)
        c.attach(pc)
        pump(c)
        self.addCleanup(lambda: (pc.stop(), pump(c)))
        self.ra.engine.create_game("tic-tac-toe", peer="K7ABC")
        pump(self.a, self.b)
        for item in self.a.sent:
            if item.data and item.data[0] == MAGIC and item.data[2] == Kind.INVITE:
                c.hear(item.data, "AG7SU", to="K7ABC", path="broadcast")
        pump(c)
        self.assertEqual(len(rc.spectators.candidates()), 1)
        sid = rc.spectators.candidates()[0]["id"]
        self.assertIsNotNone(c.card("ra-watch-" + sid.lower()))
        c.click_card("ra-watch-" + sid.lower(), "watch")
        pump(c)
        self.assertEqual(c.sent, [])
        session_id = self.rb.engine.sessions()[0]["id"]
        self.rb.engine.accept_invite(session_id)
        pump(self.a, self.b)
        for item in self.a.sent:
            if item.data and item.data[0] == MAGIC and item.data[2] == Kind.START:
                c.hear(item.data, "AG7SU", to="K7ABC", path="broadcast")
        pump(c)
        self.assertEqual(rc.spectators.session(sid)["view"]["kind"], "grid")
        self.assertEqual(c.sent, [])

    def test_queue_status_distinguishes_airtime_budget_and_radio_hold(self):
        self.a.held["broadcast"] = "receive_only"
        self.ra.engine.create_game("tic-tac-toe", peer="K7ABC")
        pump(self.a, self.b)
        self.assertIn("Ragtime transmission held", self.ra.tabs.send_feedback)
        self.assertIn("receive only", self.ra.tabs.send_feedback)
        layout = self.a.tabs["arcade"]
        self.assertTrue(any("RADIO" in x.get("label", "") and "held" in x.get("label", "")
                            for x in layout["side"]))
        from types import SimpleNamespace
        result = self.ra.transport._describe_send_state(SimpleNamespace(
            state="queued", why="budget", after_s=553.0, held="", gone=False))
        self.assertIn("9 min 13 sec", result)

    def test_old_form_still_reaches_new_peer_after_toggle(self):
        self.ra.set_legacy_game_wire(True)
        self.rb.set_legacy_game_wire(True)
        sid = self.ra.engine.create_game("tic-tac-toe", peer="K7ABC")
        pump(self.a, self.b)
        self.rb.engine.accept_invite(sid)
        pump(self.a, self.b)
        self.assertEqual(self.ra.engine.session(sid)["status"], "active")
        self.assertEqual(self.rb.engine.session(sid)["status"], "active")
        self.assertTrue(all(x.data[0] != MAGIC for x in self.a.sent + self.b.sent
                            if x.data))


if __name__ == "__main__":
    unittest.main()
