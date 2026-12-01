"""No-RF Ragtime App 1 bridge tests using Ragtime's FakeRagtime."""

from __future__ import annotations

import tempfile
import unittest

from radio_arcade.ragtime_integration import (
    MAX_FRAME,
    Reassembler,
    RagtimeArcade,
    fragment,
)
from radio_arcade.wire import Kind, Packet, encode

try:
    from ragtime_plugin import Plugin, FakeRagtime, pair, pump, start_session
except ImportError:
    Plugin = None


def packet(source="AG7SU", destination="K7ABC", payload=b""):
    return encode(Packet(1, Kind.CHAT, 0x1234, 1, 0, source, destination, payload))


class FragmentTests(unittest.TestCase):
    def test_raw_packet_keeps_original_wire_bytes(self):
        frame = packet()
        self.assertEqual(fragment(frame, 225), [frame])

    def test_max_size_round_trip_out_of_order(self):
        payload_size = MAX_FRAME - len(packet())
        frame = packet(payload=b"a" * payload_size)
        self.assertEqual(len(frame), MAX_FRAME)
        parts = fragment(frame, 225)
        self.assertEqual(len(parts), 2)
        self.assertTrue(all(len(part) <= 225 for part in parts))
        rx = Reassembler()
        self.assertIsNone(rx.receive("AG7SU", parts[1]))
        self.assertEqual(rx.receive("AG7SU", parts[0]), frame)
        self.assertIsNone(rx.receive("AG7SU", parts[0]))
        self.assertEqual(rx.receive("AG7SU", parts[1]), frame)  # ACK-loss replay

    def test_corrupt_mismatched_or_truncated_fragments_rejected(self):
        frame = packet(payload=b"x" * 212)
        parts = fragment(frame, 225)
        self.assertGreater(len(parts), 1)
        rx = Reassembler()
        self.assertIsNone(rx.receive("A", parts[0]))
        self.assertIsNone(rx.receive("B", parts[1]))  # senders do not mix
        self.assertIsNone(rx.receive("A", parts[1][:-1] + b"Z"))
        self.assertIsNone(rx.receive("A", b"\x00\xf1\x01"))
        self.assertIsNone(rx.receive("A", parts[1]))  # invalid digest


@unittest.skipUnless(
    Plugin is not None, "install Ragtime Python SDK or put it on PYTHONPATH"
)
class FakeAirTests(unittest.TestCase):
    def setUp(self):
        self.temp_a = tempfile.TemporaryDirectory()
        self.temp_b = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_a.cleanup)
        self.addCleanup(self.temp_b.cleanup)
        self.a = FakeRagtime(call="AG7SU", app=1, room_broadcast=225)
        self.b = FakeRagtime(call="K7ABC", app=1, room_broadcast=225)
        self.pa = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        self.pb = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        self.aa = RagtimeArcade(self.pa, data_dir=self.temp_a.name, enable_web=False)
        self.ab = RagtimeArcade(self.pb, data_dir=self.temp_b.name, enable_web=False)
        self.a.attach(self.pa)
        self.b.attach(self.pb)
        pair(self.a, self.b)
        pump(self.a, self.b)
        self.addCleanup(self.stop)

    def stop(self):
        self.pa.stop()
        self.pb.stop()
        pump(self.a, self.b)

    def test_invitation_creates_remote_game_and_ragtime_note(self):
        self.assertEqual(len(self.a.menu), 3)
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        sessions = self.ab.engine.sessions()
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["status"], "invited")
        self.assertTrue(self.a.sent[0].start)
        self.assertIn("Tic-tac-toe", self.a.sent[0].notice)
        self.assertEqual(self.a.sent[0].path, "broadcast")
        self.assertTrue(any("invited" in x[1] for x in self.b.notes))
        self.assertIn("AG7SU", self.ab._station_menus or {})
        self.assertTrue(
            any(
                item["id"].startswith("accept:")
                for item in self.ab._station_menus["AG7SU"]
            )
        )

    def test_accept_from_station_menu(self):
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        sid = self.ab.engine.sessions()[0]["id"]
        # Accept from sender's right-click menu instead of opening a game UI.
        self.b.invoke_menu("accept:" + sid, "AG7SU")
        pump(self.a, self.b)
        self.assertIn(self.ab.engine.session(sid)["status"], ("accepted", "active"))
        self.assertTrue(any(s.data for s in self.b.sent))

    def test_game_action_and_commit_end_to_end(self):
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        sid = self.ab.engine.sessions()[0]["id"]
        self.ab.engine.accept_invite(sid)
        pump(self.a, self.b)
        self.assertEqual(self.aa.engine.session(sid)["status"], "active")
        self.assertEqual(self.ab.engine.session(sid)["status"], "active")
        self.assertEqual(self.aa.engine.session(sid)["current_player"], "AG7SU")
        self.aa.engine.legal_action(sid, bytes([0]))
        pump(self.a, self.b)
        for bridge in (self.aa, self.ab):
            self.assertEqual(bridge.engine.session(sid)["revision"], 1)
            self.assertEqual(bridge.engine.session(sid)["view"]["cells"][0], "X")

    def test_turn_changes_create_deduplicated_ragtime_notes_and_background_bell(self):
        start_session(self.a, self.b, has_app=True)
        pump(self.a, self.b)
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        sid = self.ab.engine.sessions()[0]["id"]
        tab = "game:" + sid
        self.aa.tabs.show_game(sid)
        self.ab.tabs.show_game(sid)
        pump(self.a, self.b)
        self.ab.engine.accept_invite(sid)
        pump(self.a, self.b)

        def turn_notes(host):
            return [item for item in host.notes if "Your turn in" in item[1]]

        self.assertEqual(len(turn_notes(self.a)), 1)
        self.assertEqual(len(turn_notes(self.b)), 0)
        self.assertEqual(turn_notes(self.a)[0][0], "session")
        self.assertEqual(turn_notes(self.a)[0][2], "K7ABC")
        self.assertIn("Tic-tac-toe", turn_notes(self.a)[0][1])
        # Both game tabs are open, so their turn banners are sufficient.
        self.assertEqual((self.a.bells, self.b.bells), (0, 0))

        # Duplicate state/sync updates must not create duplicate notifications.
        self.aa.engine._emit(
            "session_updated", sid, session=self.aa.engine.session(sid)
        )
        pump(self.a, self.b)
        self.assertEqual(len(turn_notes(self.a)), 1)

        # A closed game tab gets a local Ragtime beep as well as the chat note.
        self.b.close_tab(tab)
        pump(self.a, self.b)
        before_bell = self.b.bells
        self.aa.engine.legal_action(sid, bytes([0]))
        pump(self.a, self.b)
        self.assertEqual(len(turn_notes(self.a)), 1)
        self.assertEqual(len(turn_notes(self.b)), 1)
        self.assertEqual(turn_notes(self.b)[0][0], "session")
        self.assertEqual(turn_notes(self.b)[0][2], "AG7SU")
        self.assertIn("AG7SU", turn_notes(self.b)[0][1])
        self.assertEqual(self.b.bells, before_bell + 1)

        # Repeated sync cannot beep again or duplicate the chat note.
        self.ab.engine._emit(
            "session_updated", sid, session=self.ab.engine.session(sid)
        )
        pump(self.a, self.b)
        self.assertEqual(len(turn_notes(self.b)), 1)
        self.assertEqual(self.b.bells, before_bell + 1)

        # When the opponent moves back to us, our still-open tab suppresses
        # the beep but the local Session note is still recorded.
        self.ab.engine.legal_action(sid, bytes([1]))
        pump(self.a, self.b)
        self.assertEqual(len(turn_notes(self.a)), 2)
        self.assertEqual(turn_notes(self.a)[-1][0], "session")
        self.assertEqual(self.a.bells, 0)

    def test_table_chat_gets_local_ragtime_note(self):
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        sid = self.ab.engine.sessions()[0]["id"]
        self.ab.engine.accept_invite(sid)
        pump(self.a, self.b)
        self.ab._last_note = 0
        self.aa.engine.send_chat(sid, "Nice move")
        pump(self.a, self.b)
        self.assertTrue(any("Nice move" in item[1] for item in self.b.notes))

    def test_large_frame_fragmented_and_reassembled(self):
        seen = []
        self.ab.transport.on_frame = seen.append
        frame = packet(payload=b"Q" * (MAX_FRAME - len(packet())))
        self.aa.transport.send(frame)
        pump(self.a, self.b)
        self.assertEqual(seen, [frame])
        self.assertEqual(len(self.a.sent), 2)
        self.assertTrue(all(len(s.data) <= 225 for s in self.a.sent))

    def test_retries_coalesced_while_ragtime_holds_message(self):
        self.a.auto = False
        frame = packet()
        self.aa.transport.send(frame)
        pump(self.a, self.b)
        for _ in range(6):
            self.aa.transport.send(frame)
        pump(self.a, self.b)
        self.assertEqual(len(self.a.sent), 1)
        self.a.transmit()
        pump(self.a, self.b)
        self.assertEqual(len(self.a.sent), 1)

    def test_session_path_when_ragchew_has_app(self):
        start_session(self.a, self.b, has_app=True)
        pump(self.a, self.b)
        self.a.invoke_menu("game:nim", "K7ABC")
        pump(self.a, self.b)
        self.assertGreater(len(self.a.sent), 0)
        self.assertEqual(self.a.sent[0].path, "session")
        self.assertEqual(len(self.ab.engine.sessions()), 1)

    def test_session_notice_click_opens_existing_game_without_transmission(self):
        """PR #229 also links plugin notices in Ragtime's Session tab."""
        start_session(self.a, self.b, has_app=True)
        pump(self.a, self.b)
        self.a.invoke_menu("game:nim", "K7ABC")
        pump(self.a, self.b)
        notice = next(sent for sent in self.a.sent if sent.notice)
        self.assertEqual(notice.path, "session")
        sid = self.ab.engine.sessions()[0]["id"]
        before = (len(self.a.sent), len(self.b.sent))
        self.assertNotIn("game:" + sid, self.ab.tabs.opened)
        self.b.open_notice(
            notice.data,
            sender="AG7SU",
            to="K7ABC",
            path="session",
            notice=notice.notice,
        )
        pump(self.a, self.b)
        self.assertIn("game:" + sid, self.ab.tabs.opened)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.assertEqual(self.b.errors, [])

    def test_spoofed_embedded_callsign_rejected(self):
        self.b.hear(packet(source="N0EVIL"), sender="AG7SU", to="K7ABC")
        pump(self.a, self.b)
        self.assertEqual(self.ab.engine.sessions(), [])

    def test_ragtime_host_offline_holds_no_new_rf_send(self):
        self.a.set_host(False)
        pump(self.a, self.b)
        self.aa.transport.send(packet())
        pump(self.a, self.b)
        self.assertEqual(self.a.sent, [])
        self.a.set_host(True)
        pump(self.a, self.b)
        self.assertEqual(len(self.a.sent), 1)

    def test_local_browser_origin_and_radio_settings_are_protected(self):
        import json
        import urllib.error
        import urllib.request

        self.aa._close_engine()
        self.aa.enable_web = True
        self.aa._create_engine()
        self.assertIsNotNone(self.aa.server)
        base = "http://127.0.0.1:%s" % self.aa.server.server_port

        def request(origin):
            req = urllib.request.Request(
                base + "/api/settings",
                data=b"{}",
                headers={"Content-Type": "application/json", "Origin": origin},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=3) as response:
                    return response.status, json.loads(response.read())
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read())

        code, data = request("https://not-radio-arcade.example")
        self.assertEqual(code, 403)
        code, data = request(base)
        self.assertEqual(code, 400)
        self.assertIn("Ragtime", data["error"])
        with urllib.request.urlopen(base + "/api/state", timeout=3) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())["callsign"], "AG7SU")
        req = urllib.request.Request(
            base + "/api/state", headers={"Host": "hostile.example"}
        )
        with self.assertRaises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req, timeout=3)
        self.assertEqual(exc.exception.code, 403)


if __name__ == "__main__":
    unittest.main()
