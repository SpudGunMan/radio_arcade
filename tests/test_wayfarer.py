"""Wayfarer deterministic generation, atomic expeditions and real two-station RF path."""
import tempfile
import unittest
import shutil
import subprocess
from pathlib import Path

from radio_arcade.games.wayfarer import WayfarerGame, room, step, parse_expedition, relic_slots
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
                         15 + (len(relic_slots(self.seed))+7)//8)
        self.assertLess(len(self.game.encode_state(self.state)), 40)
        self.assertEqual(self.game.decode_state(self.game.encode_state(self.state)), self.state)

    def test_compact_codec_roundtrip_across_seeds_and_rosters(self):
        for seed in range(35):
            for n in range(1, 5):
                players = tuple(f"PLAYER{i}" for i in range(n))
                state = self.game.new_seeded_state(players, seed)
                wire = self.game.encode_state(state)
                self.assertEqual(len(wire), 11+2*n+(len(relic_slots(seed))+7)//8)
                self.assertEqual(self.game.decode_state(wire), state)

    def test_compose_and_validate_commands_before_transmitting(self):
        self.assertEqual(parse_expedition("east 2, south, search"), bytes((1, 1, 2, 4)))
        self.assertEqual(parse_expedition("e e s take"), bytes((1, 1, 2, 4)))
        self.assertEqual(parse_expedition("look"), b"")
        for command in ("", "search 2", "jump", "north 9", "east 8 search", "north -2", "east 2 2"):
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
