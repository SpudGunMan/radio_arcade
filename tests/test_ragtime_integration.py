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
from radio_arcade.wire import Kind, Packet, decode, encode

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

    def test_queued_budget_countdown_tracks_ragtime_without_resubmitting(self):
        self.a.auto = False  # Otherwise FakeRagtime transmits during pump.
        self.aa.transport.send(packet())
        pump(self.a, self.b)
        self.assertEqual(len(self.a.sent), 1)
        pending = self.a.sent[0]
        self.a.notify("send.state", {"id": pending.id, "state": "queued",
                                     "why": "budget", "after_s": 65})
        pump(self.a, self.b)
        self.assertIn("01:05", self.aa.tabs.send_feedback)
        self.a.advance(1)
        self.assertIn("01:04", self.aa.tabs.send_feedback)
        self.assertEqual(len(self.a.sent), 1, "countdown must not create RF")
        self.a.transmit()
        pump(self.a, self.b)
        self.assertNotIn("01:04", self.aa.tabs.send_feedback)

    def test_invitation_creates_remote_game_and_actionable_ragtime_card(self):
        self.assertEqual(len(self.a.menu), 5)
        self.assertIn("web", [item["id"] for item in self.a.menu])
        self.assertIn("geo", [item["id"] for item in self.a.menu])
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        sessions = self.ab.engine.sessions()
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["status"], "invited")
        self.assertTrue(self.a.sent[0].start)
        self.assertFalse(self.a.sent[0].notice)  # card replaces duplicate App notes
        self.assertEqual(self.a.sent[0].path, "broadcast")
        card = next(c for c in self.b.cards if c["id"].startswith("ra-"))
        self.assertEqual(card["tab"], "broadcast")
        self.assertEqual(card["call"], "AG7SU")
        self.assertIn("invited you to Tic-tac-toe", card["text"])
        self.assertEqual({b["id"] for b in card["buttons"]}, {"accept", "open"})
        self.assertEqual(card["picture"]["width"], 320)
        self.assertEqual(card["picture"]["height"], 122)
        picture_ops = card["picture"]["ops"]
        titles = [op[3] for op in picture_ops if op[0] == "text"]
        self.assertIn("RADIO ARCADE  /  GAME TABLE", titles)
        self.assertIn("INVITED BY", titles)
        self.assertIn("AG7SU", titles)
        self.assertIn("MATCH #" + sessions[0]["id"][-4:].upper(), titles)
        self.assertIn("Tic-tac-toe", titles)
        # The peer is large/bold, while the match ID remains a small badge.
        def text_font(target):
            last_font = None
            for op in picture_ops:
                if op[0] == "font":
                    last_font = op
                if op[0] == "text" and op[3] == target:
                    return last_font
            self.fail("Missing card text %r" % target)
        call_font = text_font("AG7SU")
        match_font = text_font("MATCH #" + sessions[0]["id"][-4:].upper())
        self.assertEqual(call_font[1], 18)
        self.assertTrue(call_font[2].get("bold"))
        self.assertLess(match_font[1], call_font[1])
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

    def test_turn_changes_update_one_actionable_card_and_background_bell(self):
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

        def game_card(host):
            return next(c for c in host.cards if c["id"].startswith("ra-"))

        a_card = game_card(self.a)
        b_card = game_card(self.b)
        self.assertIn("Your turn in Tic-tac-toe", a_card["text"])
        self.assertIn("AG7SU to move in Tic-tac-toe", b_card["text"])
        self.assertEqual(a_card["tab"], "session")
        self.assertEqual(b_card["tab"], "session")
        # Both stations see the *other* callsign, even when it is not
        # explicitly mentioned by the local turn-status text.
        for card, expected in ((a_card, "K7ABC"), (b_card, "AG7SU")):
            labels = [op[3] for op in card["picture"]["ops"] if op[0] == "text"]
            self.assertIn(expected, labels)
            self.assertIn("OPPONENT", labels)
            self.assertNotIn("YOUR STATION", labels)
            self.assertIn(expected, card["text"])
        self.assertEqual(len(self.a.cards), 1)
        self.assertEqual(len(self.b.cards), 1)
        # The game tabs are open, so their turn banners are enough.
        self.assertEqual((self.a.bells, self.b.bells), (0, 0))
        self.assertFalse(
            any("Your turn in" in note[1] for note in self.a.notes + self.b.notes)
        )

        # Duplicate state/sync updates replace nothing and create no new card.
        before = dict(game_card(self.a))
        self.aa.engine._emit(
            "session_updated", sid, session=self.aa.engine.session(sid)
        )
        pump(self.a, self.b)
        self.assertEqual(len(self.a.cards), 1)
        self.assertEqual(game_card(self.a), before)

        # A closed game tab gets a local Ragtime beep and an updated turn card.
        self.b.close_tab(tab)
        pump(self.a, self.b)
        before_bell = self.b.bells
        self.aa.engine.legal_action(sid, bytes([0]))
        pump(self.a, self.b)
        self.assertIn("K7ABC to move in Tic-tac-toe", game_card(self.a)["text"])
        self.assertIn("Your turn in Tic-tac-toe", game_card(self.b)["text"])
        self.assertEqual(self.b.bells, before_bell + 1)
        self.assertEqual(len(self.b.cards), 1)

        # Repeated sync cannot duplicate the card or beep again.
        self.ab.engine._emit(
            "session_updated", sid, session=self.ab.engine.session(sid)
        )
        pump(self.a, self.b)
        self.assertEqual(len(self.b.cards), 1)
        self.assertEqual(self.b.bells, before_bell + 1)

        # When the opponent moves back to us, the open tab suppresses the beep.
        self.ab.engine.legal_action(sid, bytes([1]))
        pump(self.a, self.b)
        self.assertIn("Your turn in Tic-tac-toe", game_card(self.a)["text"])
        self.assertIn("AG7SU to move in Tic-tac-toe", game_card(self.b)["text"])
        self.assertEqual(self.a.bells, 0)

    def test_card_open_is_local_and_accept_is_an_explicit_game_action(self):
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        sid = self.ab.engine.sessions()[0]["id"]
        card = next(c for c in self.b.cards if c["id"].startswith("ra-"))
        before = len(self.b.sent)

        # Opening a card only navigates to the game tab; it sends no RF frame.
        self.b.click_card(card["id"], "open")
        pump(self.a, self.b)
        self.assertIn("game:" + sid.lower(), self.ab.tabs.opened)
        self.assertEqual(len(self.b.sent), before)

        # Accept is the one explicit card action that sends the normal
        # Radio Arcade ACCEPT packet. It is never a chat message.
        self.b.click_card(card["id"], "accept")
        pump(self.a, self.b)
        from radio_arcade.ragtime_short import MAGIC, expand_game_packet
        sent = [expand_game_packet(item.data, sender="K7ABC", recipient=item.to or "*")
                if item.data[0] == MAGIC else decode(item.data)
                for item in self.b.sent if item.data]
        self.assertTrue(
            any(isinstance(item, Packet) and item.kind == Kind.ACCEPT for item in sent)
        )
        self.assertFalse(
            any(isinstance(item, Packet) and item.kind == Kind.CHAT for item in sent)
        )
        self.assertEqual(self.ab.engine.session(sid)["status"], "active")
        # A stale/delayed Accept click after the invitation has been consumed
        # may navigate, but it must never send a second ACCEPT frame.
        sent_after_accept = len(self.b.sent)
        self.b.click_card(card["id"], "accept")
        pump(self.a, self.b)
        self.assertEqual(len(self.b.sent), sent_after_accept)

    def test_invitation_card_restores_after_plugin_restart_without_airtime(self):
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        sid = self.ab.engine.sessions()[0]["id"]
        self.assertEqual(self.ab.engine.session(sid)["status"], "invited")
        # Simulate a restart with the same persistent state but a fresh UI.
        self.pb.stop()
        pump(self.a, self.b)
        returned_host = FakeRagtime(call="K7ABC", app=1, room_broadcast=225)
        returned_plugin = Plugin(
            app=1, name="Radio Arcade", version="0.3.0", max_data=240
        )
        returned_bridge = RagtimeArcade(
            returned_plugin, data_dir=self.temp_b.name, enable_web=False
        )
        returned_host.attach(returned_plugin)
        pump(returned_host)
        self.addCleanup(returned_plugin.stop)
        self.assertEqual(returned_bridge.engine.session(sid)["status"], "invited")
        restored = [
            c for c in returned_host.cards if c["id"].startswith("ra-")
        ]
        self.assertEqual(len(restored), 1)
        self.assertEqual({b["id"] for b in restored[0]["buttons"]}, {"accept", "open"})
        self.assertEqual(returned_host.sent, [])
        self.assertEqual(returned_host.bells, 0)

    def test_two_games_against_same_station_have_distinct_match_cards(self):
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        first = self.ab.engine.sessions()[0]["id"]
        self.ab.engine.accept_invite(first)
        pump(self.a, self.b)
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        ids = {s["id"] for s in self.ab.engine.sessions()}
        self.assertEqual(len(ids), 2)
        # Ragtime accepts but drops a second new card within two seconds.
        # The plugin should queue it instead of silently losing the shortcut.
        self.assertEqual(len(self.b.cards), 1)
        self.b.advance(2.3)
        pump(self.a, self.b)
        cards = [c for c in self.b.cards if c["id"].startswith("ra-")]
        self.assertEqual(len(cards), 2)
        for sid in ids:
            card = next(c for c in cards if sid.lower() in c["id"])
            number = sid[-4:].upper()
            self.assertIn("Match " + number, card["text"])
            labels = [
                op[3] for op in card["picture"]["ops"] if op[0] == "text"
            ]
            self.assertIn("Tic-tac-toe", labels)
            self.assertIn("AG7SU", labels)
            self.assertIn("MATCH #" + number, labels)

    def test_card_sender_and_legacy_receiver_still_show_an_invitation(self):
        # Mixed Ragtime versions must not lose the invite just because the
        # sender supports native cards and suppresses redundant App notes.
        self.pa.has_cards = True
        self.pb.has_cards = False
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        self.assertFalse(self.a.sent[0].notice)
        self.assertTrue(
            any("invited you to Tic-tac-toe" in note[1] for note in self.b.notes)
        )

    def test_legacy_ragtime_without_cards_keeps_text_note_fallback(self):
        self.pa.has_cards = False
        self.pb.has_cards = False
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        self.assertTrue(
            any("invited you to Tic-tac-toe" in note[1] for note in self.b.notes)
        )
        sid = self.ab.engine.sessions()[0]["id"]
        self.ab.engine.accept_invite(sid)
        pump(self.a, self.b)
        self.assertTrue(
            any("Your turn in Tic-tac-toe" in note[1] for note in self.a.notes)
        )
        self.assertEqual(self.a.cards, [])
        self.assertEqual(self.b.cards, [])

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
        """Legacy Session notices remain actionable when cards are unavailable."""
        self.pa.has_cards = False
        self.pb.has_cards = False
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
