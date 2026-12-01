"""Wayfarer deterministic generation, atomic expeditions and real two-station RF path."""
import tempfile
import unittest
import shutil
import subprocess
from pathlib import Path

from radio_arcade.games.wayfarer import (WayfarerGame, room, step, parse_expedition,
                                         relic_slots, world_relic_slots, story_positions,
                                         puzzle_answer, KEYS, room_prose)
from radio_arcade.games.base import builtin_registry
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind, decode_action
from tests.test_hosted import Air


class WayfarerRules(unittest.TestCase):
    def setUp(self):
        self.game = WayfarerGame()
        self.players = ("N0AAA", "N0BBB")
        self.seed = 0x12345678ABCDEF00
        self.state = self.game.new_seeded_state(self.players, self.seed)

    def test_registry_and_seed_generation(self):
        game = builtin_registry(False).by_key("wayfarer")
        self.assertEqual(game.game_id, 18)
        self.assertEqual(game.ui_clients, ("desktop", "tui", "web", "ragtime"))
        self.assertEqual([(room(self.seed, i), room(self.seed, i)) for i in range(256)],
                         [(room(self.seed, i), room(self.seed, i)) for i in range(256)])
        self.assertNotEqual([room(self.seed, i) for i in range(256)],
                            [room(self.seed ^ 1, i) for i in range(256)])
        self.assertEqual(len(self.game.encode_state(self.state)),
                         12 + 3*len(self.players) + (len(world_relic_slots(self.seed))+7)//8)
        self.assertLess(len(self.game.encode_state(self.state)), 40)
        self.assertEqual(self.game.decode_state(self.game.encode_state(self.state)), self.state)

    def test_compact_codec_roundtrip_across_seeds_and_rosters(self):
        for seed in range(35):
            for n in range(1, 5):
                players = tuple(f"PLAYER{i}" for i in range(n))
                state = self.game.new_seeded_state(players, seed)
                wire = self.game.encode_state(state)
                self.assertEqual(len(wire), 12+3*n+(len(world_relic_slots(seed))+7)//8)
                self.assertEqual(self.game.decode_state(wire), state)

    def test_compose_and_validate_commands_before_transmitting(self):
        self.assertEqual(parse_expedition("east 2, south, search"), bytes((1, 1, 2, 4)))
        self.assertEqual(parse_expedition("e e s take"), bytes((1, 1, 2, 5)))
        self.assertEqual(parse_expedition("take sigil, answer east"), bytes((5, 7)))
        self.assertEqual(parse_expedition("inventory"), b"")
        self.assertEqual(parse_expedition("look"), b"")
        for command in ("", "search 2", "jump", "north 9", "east 8 search", "north -2", "east 2 2", "answer", "answer search"):
            with self.subTest(command=command), self.assertRaises(ValueError):
                parse_expedition(command)
        for direction in (0, 3):
            with self.assertRaises(ValueError):
                self.game.apply_action(self.state, self.players, self.players[0], bytes([direction]))
        self.assertEqual(self.game.describe_action(parse_expedition("east 2, search")), "east, east, search")

    @unittest.skipUnless(shutil.which("node"), "Node.js not available")
    def test_browser_parser_matches_native_commands(self):
        source = (Path(__file__).parents[1]/"radio_arcade/web_assets/app.js").read_text()
        body = source.split("function compileWayfarer(text) {", 1)[1].split(
            "\nfunction renderWayfarer", 1)[0]
        js = "function compileWayfarer(text) {" + body + "\n" + (
            "if(JSON.stringify(compileWayfarer('east 2, south, search')) !== '[1,1,2,4]') throw Error('incorrect JS encoding');"
            "if(compileWayfarer('look').length !== 0) throw Error('look should be local');"
            "try{compileWayfarer('east 8, search');throw Error('overflow accepted')}catch(e){if(e.message==='overflow accepted')throw e;}"
        )
        result = subprocess.run(["node", "-e", js], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_preview_is_local_only(self):
        state_before = self.game.encode_state(self.state)
        result = self.game.preview_expedition(self.state, self.players, self.players[0], "east 2, south, search")
        self.assertEqual(result["location"], 18)
        self.assertEqual(result["room"], room(self.seed, 18)[0])
        self.assertEqual(self.game.preview_expedition(self.state, self.players, self.players[0], "look")["location"], 0)
        self.assertEqual(self.game.encode_state(self.state), state_before)

    def test_legacy_snapshot_remains_playable_and_identical(self):
        legacy = dict(version=1, n=2, seed=self.seed, turn=0,
                      positions=[0, 0], scores=[0, 0], claimed=0,
                      finished=False, winner=-1)
        packet = self.game.encode_state(legacy)
        self.assertEqual(packet[0], 1)
        self.assertEqual(self.game.decode_state(packet), legacy)
        next_state = self.game.apply_action(legacy, self.players, self.players[0], b"\x01\x04")
        self.assertEqual(next_state["version"], 1)
        self.assertEqual(self.game.decode_state(self.game.encode_state(next_state)), next_state)

    def test_story_world_objects_and_keyed_inscription(self):
        game = self.game
        player = ("SOLO",)
        state = game.new_seeded_state(player, self.seed)
        keys, vaults = story_positions(self.seed)
        self.assertEqual(len(set(keys + vaults)), 8)
        def travel_to(destination):
            nonlocal state
            x, y = state["positions"][0] % 16, state["positions"][0] // 16
            new_x, new_y = destination % 16, destination // 16
            actions = ([1] * (new_x - x) if new_x >= x else [3] * (x-new_x))
            actions += ([2] * (new_y-y) if new_y >= y else [0] * (y-new_y))
            while actions:
                packet = bytes(actions[:8]); actions = actions[8:]
                state = game.apply_action(state, player, "SOLO", packet)
        travel_to(keys[0])
        self.assertIn(KEYS[0], game.view_model(state, player)["description"])
        before = state
        state = game.apply_action(state, player, "SOLO", parse_expedition("take sigil"))
        self.assertEqual(state["inventory"], [1])
        self.assertEqual(before["inventory"], [0])
        self.assertEqual(game.decode_state(game.encode_state(state)), state)
        state = game.apply_action(state, player, "SOLO", bytes([5]))
        self.assertEqual(state["inventory"], [1])
        travel_to(vaults[0])
        self.assertIn("inscription", game.view_model(state, player)["description"])
        if puzzle_answer(self.seed, 0) != 0:
            with self.assertRaisesRegex(ValueError, "direction"):
                game.apply_action(state, player, "SOLO", bytes([6]))
        state = game.apply_action(state, player, "SOLO", bytes([6+puzzle_answer(self.seed, 0), 4]))
        self.assertEqual(state["gates"] & 1, 1)
        self.assertEqual(state["claimed"] >> vaults[0] & 1, 1)
        self.assertEqual(game.decode_state(game.encode_state(state)), state)

    def test_single_relic_cannot_be_claimed_twice(self):
        target = next(i for i in range(1, 256) if i%16+i//16 <= 7 and room(self.seed,i)[1])
        action = bytes([1]*(target%16) + [2]*(target//16) + [4])
        first = self.game.apply_action(self.state, self.players, self.players[0], action)
        self.assertEqual(first["scores"], [1,0])
        second = self.game.apply_action(first, self.players, self.players[1], action)
        self.assertEqual(second["scores"], [1,0])
        self.assertEqual(self.game.decode_state(self.game.encode_state(second)), second)

    def test_invalid_recovery_state_rejected(self):
        raw = bytearray(self.game.encode_state(self.state))
        for index, value in ((0, 3), (1, 5), (2, 2), (11+2, 20)):
            corrupted = raw.copy()
            corrupted[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.game.decode_state(bytes(corrupted))


class WayfarerRadio(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.air = Air()
        self.host = ArcadeService("N0AAA", self.air.station(),
                                  SessionStore(Path(self.directory.name)/"host.sqlite3"))
        self.guest = ArcadeService("N0BBB", self.air.station(),
                                   SessionStore(Path(self.directory.name)/"guest.sqlite3"))

    def tearDown(self):
        self.host.close()
        self.guest.close()
        self.directory.cleanup()

    def test_local_journal_records_drafts_without_rf_and_survives_restart(self):
        sid = self.host.create_game("wayfarer", hosted=True)
        self.air.pump()
        self.guest.join_game(sid)
        self.air.pump()
        self.host.start_game(sid)
        self.air.pump()
        self.air.frames.clear()
        before = self.host.session(sid)["state"]
        preview = self.host.preview_wayfarer(sid, "east 2, south, search")
        self.assertEqual(preview["location"], 18)
        self.assertEqual(preview["visited"], [0, 1, 2, 18])
        self.assertEqual(preview["journal"]["explored"], 4)
        self.assertEqual(preview["journal"]["confirmed"], 1)
        self.assertEqual(self.air.frames, [])
        self.assertEqual(self.host.session(sid)["state"], before)
        changes = self.host.store.db.total_changes
        self.host.session(sid)
        self.host.session(sid)
        self.assertEqual(self.host.store.db.total_changes, changes, "idle reads must not write the journal")
        self.assertEqual(self.guest.session(sid)["state"], before)
        self.host.store.note_wayfarer_room(sid, self.host.callsign, 18, "Cold stone floor")
        self.assertIn("Cold stone floor", str(self.host.wayfarer_journal(sid)))
        path = Path(self.directory.name)/"host.sqlite3"
        from radio_arcade.store import SessionStore
        restored = SessionStore(path)
        try:
            entries = restored.wayfarer_journal(sid, self.host.callsign)
            self.assertEqual(entries["explored"], 4)
            self.assertEqual(entries["confirmed"], 1)
            self.assertTrue(any(item["note"] == "Cold stone floor" for item in entries["recent"]))
        finally:
            restored.close()

    def test_dropped_commit_recovers_with_snapshot(self):
        sid = self.host.create_game("wayfarer", hosted=True)
        self.air.pump()
        self.guest.join_game(sid)
        self.air.pump()
        self.host.start_game(sid)
        self.air.pump()
        original = self.guest.session(sid)["state"]
        self.air.drop = lambda packet, radio: packet.kind == Kind.COMMIT and radio is self.guest.transport
        self.host.legal_action(sid, bytes([1, 1, 4]))
        self.air.pump()
        self.assertEqual(self.guest.session(sid)["state"], original)
        self.air.drop = None
        self.guest.request_sync(sid)
        self.air.pump()
        self.assertEqual(self.guest.session(sid)["state"], self.host.session(sid)["state"])

    def test_session_id_is_seed_and_compact_expeditions_converge(self):
        sid = self.host.create_game("wayfarer", hosted=True)
        self.air.pump()
        self.guest.join_game(sid)
        self.air.pump()
        self.host.start_game(sid)
        self.air.pump()
        game = self.host.registry.by_key("wayfarer")
        state = game.decode_state(self.host.session(sid)["state"])
        self.assertEqual(state["seed"], int(sid, 16))
        self.assertEqual(self.guest.session(sid)["state"], self.host.session(sid)["state"])
        self.air.frames.clear()
        self.host.legal_action(sid, parse_expedition("east 2, south, search"))
        self.air.pump()
        self.guest.legal_action(sid, parse_expedition("east 2, south, search"))
        self.air.pump()
        self.assertEqual(self.guest.session(sid)["state"], self.host.session(sid)["state"])
        actions = [packet for packet in self.air.frames if packet.kind in (Kind.ACTION, Kind.COMMIT)]
        self.assertEqual(len(actions), 3)
        self.assertTrue(all(decode_action(p.payload)[1] == bytes([1, 1, 2, 4]) for p in actions))
        self.assertFalse(any(p.kind == Kind.SNAPSHOT for p in self.air.frames))
        self.guest.request_sync(sid)
        self.air.pump()
        self.assertEqual(self.guest.session(sid)["state"], self.host.session(sid)["state"])


class WayfarerWeb(unittest.TestCase):
    def test_web_preview_is_explicitly_no_tx_and_journaled(self):
        import json
        import os
        from unittest.mock import patch
        from radio_arcade.settings import Settings
        from radio_arcade.web import WebController
        with tempfile.TemporaryDirectory() as directory, patch.dict(
                os.environ, {"RADIO_ARCADE_HOME": directory}):
            controller = WebController(Settings(callsign="N0AAA", transport="practice"))
            try:
                status, created = controller.dispatch("POST", "/api/command", json.dumps({
                    "command": "create_game", "game": "wayfarer"}).encode())
                self.assertEqual(status, 200)
                sid = created["session_id"]
                status, result = controller.dispatch("POST", "/api/command", json.dumps({
                    "command": "preview_wayfarer", "session_id": sid,
                    "text": "east 2, south, search"}).encode())
                self.assertEqual(status, 200)
                self.assertEqual(result["preview"]["location"], 18)
                self.assertEqual(result["preview"]["journal"]["explored"], 4)
                self.assertEqual(controller.engine.session(sid)["revision"], 0)
            finally:
                controller.close()

    def test_practice_api_and_local_generated_room_data(self):
        import json
        import os
        from unittest.mock import patch
        from radio_arcade.settings import Settings
        from radio_arcade.web import WebController
        with tempfile.TemporaryDirectory() as directory, patch.dict(
                os.environ, {"RADIO_ARCADE_HOME": directory}):
            controller = WebController(Settings(callsign="N0AAA", transport="practice"))
            try:
                status, result = controller.dispatch("POST", "/api/command", json.dumps({
                    "command": "create_game", "game": "wayfarer"}).encode())
                self.assertEqual(status, 200)
                sid = result["session_id"]
                view = result["session"]["view"]
                self.assertEqual(view["kind"], "table-game")
                self.assertEqual(len(view["tile_codes"]), 256)
                self.assertEqual(view["seed"], sid)
                self.assertEqual(result["session"]["current_player"], "N0AAA")
                status, reply = controller.dispatch("POST", "/api/command", json.dumps({
                    "command": "legal_action", "session_id": sid,
                    "action": parse_expedition("east 2, search").hex()}).encode())
                self.assertEqual(status, 200)
                self.assertEqual(reply["session"]["revision"], 1)
                self.assertEqual(reply["session"]["view"]["location"], 2)
            finally:
                controller.close()


if __name__ == "__main__":
    unittest.main()
