"""Spectator UI and RX-only transport regression tests on a real Ragtime fake."""
from __future__ import annotations

import tempfile
import unittest

from radio_arcade.ragtime_integration import RagtimeArcade
from radio_arcade.spectator import PassiveTransport
from radio_arcade.wire import Kind, Packet, encode, encode_action, encode_roster_state
from radio_arcade.games.tictactoe import TicTacToeGame

try:
    from ragtime_plugin import Plugin, FakeRagtime, pump
except ImportError:
    Plugin = None


@unittest.skipUnless(Plugin is not None, "Ragtime SDK unavailable")
class SpectatorFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fake = FakeRagtime(call="W7OBS", app=1)
        self.plugin = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        self.bridge = RagtimeArcade(self.plugin, data_dir=self.tmp.name, enable_web=False)
        self.fake.attach(self.plugin)
        pump(self.fake)
        self.addCleanup(self.stop)
        self.sid = 0xAABBCCDD12
        self.string_id = f"{self.sid:016X}"
        self.tab = "watch:" + self.string_id
        self.card_id = "ra-watch-" + self.string_id.lower()

    def stop(self):
        self.plugin.stop()
        pump(self.fake)

    def send(self, kind, source="AG7SU", destination="K7ABC", payload=b"",
             sequence=0, revision=0, path="broadcast", game=1,
             claimed_source=None):
        frame = encode(Packet(game, kind, self.sid, sequence, revision,
                              claimed_source or source, destination, payload))
        self.fake.hear(frame, source, to=destination, path=path)
        pump(self.fake)
        return frame

    def invite(self):
        return self.send(Kind.INVITE)

    def started(self):
        game = TicTacToeGame()
        state = game.encode_state(game.new_state(("AG7SU", "K7ABC")))
        return self.send(Kind.START, payload=encode_roster_state(("AG7SU", "K7ABC"), state))

    def test_overheard_invite_has_distinct_watch_card_not_player_invitation(self):
        self.invite()
        c = self.fake.card(self.card_id)
        self.assertIsNotNone(c)
        self.assertEqual([b["id"] for b in c["buttons"]], ["watch"])
        self.assertIn("SPECTATOR ONLY", c["text"])
        self.assertIn("AG7SU", c["text"])
        self.assertIn("K7ABC", c["text"])
        self.assertNotIn("accept", {b["id"] for b in c["buttons"]})
        self.assertEqual(self.bridge.engine.sessions(), [])
        self.assertEqual(self.fake.sent, [])
        self.assertFalse(self.bridge.spectators.watching(self.string_id))

    def test_accept_uses_same_card_no_invitation_confusion(self):
        self.invite()
        self.send(Kind.ACCEPT, source="K7ABC", destination="AG7SU")
        matches = [c for c in self.fake.cards if c["id"] == self.card_id]
        self.assertEqual(len(matches), 1)
        self.assertIn("Accepted", matches[0]["text"])
        self.assertEqual([b["id"] for b in matches[0]["buttons"]], ["watch"])
        self.assertEqual(self.bridge.engine.sessions(), [])
        self.assertEqual(self.fake.sent, [])
        # Unrelated ACCEPT cannot change state.
        self.send(Kind.ACCEPT, source="N0BAD", destination="AG7SU")
        self.assertTrue(self.bridge.spectators.candidate(self.string_id)["accepted"])

    def test_accept_alone_discovers_game_for_read_only_watch(self):
        self.send(Kind.ACCEPT, source="K7ABC", destination="AG7SU")
        c = self.fake.card(self.card_id)
        self.assertIsNotNone(c)
        self.assertIn("Accepted", c["text"])
        self.assertEqual([b["id"] for b in c["buttons"]], ["watch"])
        self.fake.click_card(self.card_id, "watch")
        pump(self.fake)
        self.started()
        row = self.bridge.spectators.session(self.string_id)
        self.assertEqual(row["coordinator"], "AG7SU")
        self.assertEqual(row["view"]["kind"], "grid")
        self.assertEqual(self.fake.sent, [])

    def test_cancelled_invitation_cannot_be_watched(self):
        self.invite()
        self.send(Kind.CANCEL_INVITE, source="AG7SU", destination="K7ABC")
        c = self.fake.card(self.card_id)
        self.assertIn("Cancelled", c["text"])
        self.assertEqual(c.get("buttons", []), [])
        self.fake.click_card(self.card_id, "watch")
        pump(self.fake)
        self.assertFalse(self.bridge.spectators.watching(self.string_id))
        self.assertNotIn(self.tab, self.fake.tabs)
        self.assertEqual(self.fake.sent, [])

    def test_click_watches_without_transmitting_and_waits_for_state(self):
        self.invite()
        self.fake.click_card(self.card_id, "watch")
        pump(self.fake)
        self.assertTrue(self.bridge.spectators.watching(self.string_id))
        self.assertIn(self.tab, self.fake.tabs)
        layout = self.fake.tabs[self.tab]
        self.assertIn("READ ONLY", layout["status"])
        self.assertEqual(layout["bottom"], [])
        self.assertEqual([c.get("id") for c in layout["toolbar"] if c.get("id")], ["lobby"])
        self.assertFalse(self.bridge.spectators.session(self.string_id)["view"])
        self.assertEqual(self.fake.sent, [])
        operations = self.fake.paint(self.tab, width=740, height=620)
        self.assertTrue(operations)
        self.assertNotIn(self.tab, self.bridge.tabs.action_hitboxes)
        self.assertNotIn(self.tab, self.bridge.tabs.hitboxes)

    def test_prewatch_start_replayed_and_commits_followed_with_no_ack(self):
        self.invite()
        self.started()  # This is buffered, not an unsolicited observer table.
        self.assertEqual(self.bridge.engine.sessions(), [])
        self.fake.click_card(self.card_id, "watch")
        pump(self.fake)
        row = self.bridge.spectators.session(self.string_id)
        self.assertEqual(row["status"], "active")
        self.assertEqual(row["view"]["cells"], [" "] * 9)
        self.assertEqual(row["current_player"], "AG7SU")
        self.assertEqual(len(self.fake.sent), 0)

        # Host's authoritative COMMIT, with the result computed locally.
        self.send(Kind.COMMIT, destination="*", payload=encode_action("AG7SU", b"\x04"),
                  sequence=1, revision=1)
        row = self.bridge.spectators.session(self.string_id)
        self.assertEqual(row["revision"], 1)
        self.assertEqual(row["view"]["cells"][4], "X")
        self.assertEqual(self.fake.tabs[self.tab]["bottom"], [])
        self.assertEqual(len(self.fake.sent), 0)
        self.fake.paint(self.tab)
        self.assertNotIn(self.tab, self.bridge.tabs.hitboxes)
        self.assertNotIn(self.tab, self.bridge.tabs.action_hitboxes)

    def test_spectator_actions_are_not_exposed_and_cannot_send(self):
        self.invite()
        self.fake.click_card(self.card_id, "watch")
        pump(self.fake)
        self.started()
        controls = [c.get("id") for part in ("toolbar", "side", "bottom")
                    for c in self.fake.tabs[self.tab][part] if c.get("id")]
        for name in ("accept", "legal_action", "send-chat", "sync", "forfeit", "invite", "more"):
            self.assertNotIn(name, controls)
            # Deliberately malformed/stale callbacks must be harmless even if
            # a host attempts them without any matching visible UI control.
            self.bridge.tabs.control(self.tab, name, "accept", "change")
        self.fake.pointer(self.tab, "down", 135, 350)
        self.fake.pointer(self.tab, "up", 135, 350)
        pump(self.fake)
        with self.assertRaises((ValueError, PermissionError)):
            self.bridge.spectators.engine.legal_action(self.string_id, b"\x04")
        with self.assertRaises(PermissionError):
            PassiveTransport().send(b"rf")
        self.assertEqual(self.fake.sent, [])
        self.assertEqual(self.bridge.spectators.session(self.string_id)["revision"], 0)

    def test_ignores_session_only_spoofed_and_own_invites(self):
        self.send(Kind.INVITE, path="session")
        self.assertEqual(self.bridge.spectators.candidates(), [])
        self.send(Kind.INVITE, claimed_source="N0FAKE")
        self.assertEqual(self.bridge.spectators.candidates(), [])
        self.send(Kind.INVITE, destination="W7OBS")
        self.assertEqual(self.bridge.spectators.candidates(), [])
        self.send(Kind.INVITE, destination="*")
        self.assertEqual(self.bridge.spectators.candidates(), [])
        self.send(Kind.INVITE, source="W7OBS", destination="K7ABC")
        self.assertEqual(self.bridge.spectators.candidates(), [])

    def test_stale_card_button_does_not_start_or_join(self):
        self.invite()
        self.fake.click_card(self.card_id, "accept")
        self.fake.click_card(self.card_id, "open")
        self.fake.click_card("ra-watch-0000000000000000", "watch")
        pump(self.fake)
        self.assertFalse(self.bridge.spectators.watching(self.string_id))
        self.assertNotIn(self.tab, self.fake.tabs)
        self.assertEqual(self.fake.sent, [])


if __name__ == "__main__":
    unittest.main()
