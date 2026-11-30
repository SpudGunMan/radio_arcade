"""Ragtime-native Radio Arcade UI, exercised against Ragtime's real RPC fake."""
import tempfile
import unittest

from radio_arcade.ragtime_tabs import grid_action, grid_geometry
from radio_arcade.ragtime_integration import RagtimeArcade, fragment, MAX_FRAME
from radio_arcade.wire import Packet, Kind, encode, encode_compact

try:
    from ragtime_plugin import Plugin, FakeRagtime, pair, pump
except ImportError:
    Plugin = None


class GeometryTests(unittest.TestCase):
    def test_grid_bounds_and_occupied_squares(self):
        g = grid_geometry(640, 480, 3, 3)
        self.assertIsNotNone(g)
        x, y, size, _, _ = g
        board = {"cells": [" "] * 9}
        self.assertEqual(grid_action("tic-tac-toe", board, g, x + size / 2, y + size / 2), b"\x00")
        self.assertEqual(grid_action("tic-tac-toe", board, g, x + 2.5 * size, y + 2.5 * size), b"\x08")
        board["cells"][0] = "X"
        self.assertIsNone(grid_action("tic-tac-toe", board, g, x + size / 2, y + size / 2))
        self.assertIsNone(grid_action("tic-tac-toe", board, g, x - 1, y))
        self.assertIsNone(grid_action("tic-tac-toe", board, g, x + 3 * size, y))
        self.assertIsNone(grid_action("nim", board, g, x + size / 2, y + size / 2))

    def test_connect_four_column_and_full_column(self):
        g = grid_geometry(600, 570, 7, 6)
        x, y, size, _, _ = g
        board = {"cells": [" "] * 42}
        self.assertEqual(grid_action("connect-four", board, g, x + 3.5 * size, y + size), b"\x03")
        board["cells"][3] = "X"
        self.assertIsNone(grid_action("connect-four", board, g, x + 3.5 * size, y + size))
        self.assertIsNone(grid_action("connect-four", {"cells": []}, g, x, y))
        self.assertIsNone(grid_geometry(100, 100, 7, 6))


@unittest.skipUnless(Plugin is not None, "Ragtime's Python SDK is required")
class NativeTabTests(unittest.TestCase):
    def setUp(self):
        if not hasattr(Plugin, "open_tab"):
            self.skipTest("SDK predates native plugin tabs")
        self.temp_a = tempfile.TemporaryDirectory()
        self.temp_b = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_a.cleanup)
        self.addCleanup(self.temp_b.cleanup)
        self.a = FakeRagtime(call="AG7SU", app=1)
        self.b = FakeRagtime(call="K7ABC", app=1)
        self.pa = Plugin(app=1, name="Radio Arcade", version="0.2.3", max_data=240)
        self.pb = Plugin(app=1, name="Radio Arcade", version="0.2.3", max_data=240)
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

    def _invite(self, game="tic-tac-toe"):
        self.a.control("arcade", "new")
        pump(self.a, self.b)
        self.assertEqual(len(self.a.asks), 1)
        self.a.answer_ask({"peer": "K7ABC", "game": game})
        pump(self.a, self.b)
        sid = self.ab.engine.sessions()[0]["id"]
        self.assertIn("game:" + sid, self.a.tabs)
        self.assertIn("arcade", self.b.tabs)
        return sid

    def _accept(self, sid):
        self.b.control("arcade", "sessions", sid, "open")
        pump(self.a, self.b)
        self.assertIn("game:" + sid, self.b.tabs)
        self.b.control("game:" + sid, "accept")
        pump(self.a, self.b)
        self.assertEqual(self.aa.engine.session(sid)["status"], "active")
        self.assertEqual(self.ab.engine.session(sid)["status"], "active")

    def test_lobby_appears_unfocused_without_transmission(self):
        self.assertIn("arcade", self.a.tabs)
        self.assertFalse(self.a.tabs["arcade"].get("focus", False))
        self.assertEqual(self.a.tabs["arcade"]["title"], "Radio Arcade")
        self.assertFalse(self.a.sent)
        self.assertEqual(self.a.errors, [])

    def test_new_invitation_acceptance_and_native_tictactoe_click(self):
        sid = self._invite()
        self.assertEqual(self.ab.engine.session(sid)["status"], "invited")
        self._accept(sid)
        tab = "game:" + sid
        ops = self.a.paint(tab, width=640, height=480)
        self.assertTrue(any(op[0] == "rect" for op in ops))
        x, y, size, _, _ = grid_geometry(640, 480, 3, 3)
        self.a.pointer(tab, "down", x + size / 2, y + size / 2)
        pump(self.a, self.b)
        for bridge in (self.aa, self.ab):
            self.assertEqual(bridge.engine.session(sid)["revision"], 1)
            self.assertEqual(bridge.engine.session(sid)["view"]["cells"][0], "X")
        self.assertNotIn(("tab.paint", -32603), self.a.errors)

    def test_connect_four_board_and_turn_validation(self):
        sid = self._invite("connect-four")
        self._accept(sid)
        tab = "game:" + sid
        self.a.paint(tab, width=640, height=580)
        x, y, cell, _, _ = grid_geometry(640, 580, 7, 6)
        self.a.pointer(tab, "down", x + 4.5 * cell, y + 3 * cell)
        pump(self.a, self.b)
        self.assertEqual(self.aa.engine.session(sid)["revision"], 1)
        self.assertEqual(self.ab.engine.session(sid)["view"]["cells"][-3], "X")
        before = len(self.a.sent)
        self.a.pointer(tab, "down", x + 4.5 * cell, y + 3 * cell)
        pump(self.a, self.b)
        self.assertEqual(len(self.a.sent), before)

    def test_rendering_and_refresh_are_read_only(self):
        sid = self._invite()
        self._accept(sid)
        before = len(self.a.sent)
        self.a.paint("game:" + sid)
        self.a.control("arcade", "refresh")
        pump(self.a, self.b)
        self.assertEqual(len(self.a.sent), before)
        self.assertEqual(self.a.errors, [])

    def test_chat_and_close_reopen(self):
        sid = self._invite()
        self._accept(sid)
        tab = "game:" + sid
        self.a.control(tab, "chat-input", "hello from native tab", "change")
        pump(self.a, self.b)
        self.a.control(tab, "send-chat")
        pump(self.a, self.b)
        self.assertTrue(any("hello from native tab" in m["body"] for m in self.ab.engine.chat_history(sid)))
        self.a.close_tab(tab)
        pump(self.a, self.b)
        self.assertNotIn(tab, self.a.tabs)
        self.a.control("arcade", "sessions", sid, "open")
        pump(self.a, self.b)
        self.assertIn(tab, self.a.tabs)

    def test_ragtime_notice_links_open_received_and_own_game_invites(self):
        """PR #229's notice.opened carries the original App record bytes."""
        sid = self._invite()
        tab = "game:" + sid
        self.assertNotIn(tab, self.b.tabs)
        outgoing = next(sent for sent in self.a.sent if sent.notice)
        before = (len(self.a.sent), len(self.b.sent))

        # A received note's Radio Arcade link selects the incoming table.
        self.b.open_notice(outgoing.data, sender="AG7SU", to="K7ABC",
                           notice=outgoing.notice, path=outgoing.path)
        pump(self.a, self.b)
        self.assertIn(tab, self.b.tabs)

        # Our own sent note reopens the table after the user closed its tab.
        self.a.close_tab(tab)
        pump(self.a, self.b)
        self.assertNotIn(tab, self.a.tabs)
        self.a.open_notice(outgoing.data, sender="AG7SU", to="K7ABC",
                           notice=outgoing.notice, ours=True)
        pump(self.a, self.b)
        self.assertIn(tab, self.a.tabs)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.assertEqual(self.a.errors, [])
        self.assertEqual(self.b.errors, [])

    def test_notice_unknown_spoofed_or_malformed_opens_only_lobby(self):
        sid = self._invite()
        before = len(self.b.sent)
        known = self.ab.engine.session(sid)
        good = Packet(known["game_id"], Kind.INVITE, int(sid, 16), 1, 0,
                      "AG7SU", "K7ABC")
        bogus = [
            b"\x00",  # invalid compact packet
            b"not an Arcade record",
            encode(Packet(good.game, good.kind, good.session + 1, 1, 0,
                          good.source, good.destination)),  # session unknown
            encode(Packet(255, good.kind, good.session, 1, 0,
                          good.source, good.destination)),  # different game
            encode(Packet(good.game, good.kind, good.session, 1, 0,
                          "N0EVIL", good.destination)),  # forged inner sender
            encode(Packet(good.game, good.kind, good.session, 1, 0,
                          good.source, "N0EVIL")),  # wrong target
            encode_compact(Kind.ACTION, good.session, 1, 0, b"\x00"),
        ]
        for record in bogus:
            self.b.open_notice(record, sender="AG7SU", to="K7ABC")
        pump(self.a, self.b)
        self.assertNotIn("game:" + sid, self.b.tabs)
        self.assertIn("arcade", self.b.tabs)
        self.assertEqual(len(self.b.sent), before)  # clicking never transmits
        self.assertEqual(self.b.errors, [])

    def test_fragmented_invitation_notice_uses_first_record_header(self):
        sid = self._invite()
        row = self.ab.engine.session(sid)
        base = encode(Packet(row["game_id"], Kind.INVITE, int(sid, 16),
                             1, 0, "AG7SU", "K7ABC"))
        record = encode(Packet(row["game_id"], Kind.INVITE, int(sid, 16),
                               1, 0, "AG7SU", "K7ABC",
                               b"x" * (MAX_FRAME - len(base))))
        parts = fragment(record, 72)
        self.assertGreater(len(parts), 1)
        self.b.open_notice(parts[1], sender="AG7SU", to="K7ABC")
        pump(self.a, self.b)
        self.assertNotIn("game:" + sid, self.b.tabs)
        self.b.open_notice(parts[0], sender="AG7SU", to="K7ABC")
        pump(self.a, self.b)
        self.assertIn("game:" + sid, self.b.tabs)
        self.assertEqual(self.b.errors, [])

    def test_cancel_new_game_form_does_not_transmit(self):
        self.a.control("arcade", "new")
        pump(self.a, self.b)
        self.a.cancel_ask()
        pump(self.a, self.b)
        self.assertEqual(self.a.sent, [])
        self.assertEqual(self.aa.engine.sessions(), [])

if __name__ == "__main__":
    unittest.main()
