"""Wayfarer deterministic generation, atomic expeditions and real two-station RF path."""
import tempfile
import unittest
import shutil
import subprocess
from pathlib import Path

from radio_arcade.games.wayfarer import (WayfarerGame, room, step, parse_expedition,
                                         relic_slots, world_relic_slots, story_positions,
                                         puzzle_answer, KEYS, room_prose)
from radio_arcade.games.wayfarer_local import simulate, pack_checkin, compact_events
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
                         12 + 2*len(self.players) + (len(world_relic_slots(self.seed))+7)//8)
        self.assertLess(len(self.game.encode_state(self.state)), 40)
        self.assertEqual(self.game.decode_state(self.game.encode_state(self.state)), self.state)

    def test_compact_codec_roundtrip_across_seeds_and_rosters(self):
        for seed in range(35):
            for n in range(1, 5):
                players = tuple(f"PLAYER{i}" for i in range(n))
                state = self.game.new_seeded_state(players, seed)
                wire = self.game.encode_state(state)
                self.assertEqual(len(wire), 12+2*n+(len(world_relic_slots(seed))+7)//8)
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
        body = source.split("function compileWayfarer(text,limit=8) {", 1)[1].split(
            "\nfunction renderWayfarer", 1)[0]
        js = "function compileWayfarer(text,limit=8) {" + body + "\n" + (
            "if(JSON.stringify(compileWayfarer('east 2, south, search')) !== '[1,1,2,4]') throw Error('incorrect JS encoding');"
            "if(compileWayfarer('look').length !== 0) throw Error('look should be local');"
            "try{compileWayfarer('east 8, search');throw Error('overflow accepted')}catch(e){if(e.message==='overflow accepted')throw e;}"
            "if(compileWayfarer('east 15',64).length!==15)throw Error('local limit failed');"
        )
        result = subprocess.run(["node", "-e", js], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_large_local_commands_do_not_change_legacy_wire_actions(self):
        from radio_arcade.games.wayfarer import parse_expedition
        self.assertEqual(len(parse_expedition("east 15",limit=64)),15)
        self.assertEqual(len(parse_expedition("east 15, south 15",limit=64)),30)
        with self.assertRaises(ValueError):parse_expedition("east 15")
        with self.assertRaises(ValueError):parse_expedition("east 64, south",limit=64)

    def test_local_preview_does_not_advance_shared_world(self):
        before = self.game.encode_state(self.state)
        draft = simulate(self.state,0,0,[],"east 2, south, search")
        self.assertEqual(draft["location"],18)
        self.assertEqual(draft["visited"],[0,1,2,18])
        self.assertEqual(simulate(self.state,0,0,[],"look")["location"],0)
        self.assertEqual(self.game.encode_state(self.state),before)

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
        state = dict(game.new_seeded_state(player, self.seed), version=2)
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

    def test_v3_key_and_gate_checkin_requires_confirmed_matching_key(self):
        game = self.game
        state = self.state
        # Any actor can commit regardless of the reserved turn value.
        self.assertTrue(game.can_act(state,self.players,"N0BBB"))
        key1 = game.apply_action(state,self.players,"N0BBB",pack_checkin([(1,0)]))
        self.assertEqual(key1["inventory"],[0,1])
        self.assertEqual(game.decode_state(game.encode_state(key1)),key1)
        # Another actor cannot open a vault with someone else's sigil.
        attempt = game.apply_action(key1,self.players,"N0AAA",pack_checkin([(2,0)]))
        self.assertEqual(attempt["gates"],0)
        solved = game.apply_action(attempt,self.players,"N0BBB",pack_checkin([(2,0)]))
        self.assertEqual(solved["gates"],1)
        self.assertEqual(game.decode_state(game.encode_state(solved)),solved)

    def test_single_relic_cannot_be_claimed_twice(self):
        target=next(i for i in range(1,256) if world_relic_slots(self.seed).__contains__(i)
                    and i not in story_positions(self.seed)[1])
        a=pack_checkin([(0,target)])
        first=self.game.apply_action(self.state,self.players,self.players[1],a)
        second=self.game.apply_action(first,self.players,self.players[0],a)
        self.assertEqual(first["scores"],[0,1])
        self.assertEqual(second["scores"],[0,1])
        self.assertEqual(self.game.decode_state(self.game.encode_state(second)),second)

    def test_invalid_recovery_state_rejected(self):
        raw = bytearray(self.game.encode_state(self.state))
        for index, value in ((0, 4), (1, 5), (2, 2), (11+2, 20)):
            corrupted = raw.copy()
            corrupted[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.game.decode_state(bytes(corrupted))


def local_walk(engine, sid, target):
    """Move locally in batches, without ever submitting a radio action."""
    start = engine.store.load_wayfarer_local(sid,engine.callsign)["position"]
    x,y = start%16,start//16
    tx,ty = target%16,target//16
    route = (["east"]*(tx-x) if tx>=x else ["west"]*(x-tx))
    route += (["south"]*(ty-y) if ty>=y else ["north"]*(y-ty))
    for i in range(0,len(route),8):engine.explore_wayfarer(sid,", ".join(route[i:i+8]))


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

    def test_play_expedition_batches_prior_discoveries_on_one_radio_action(self):
        sid=self.host.create_game("wayfarer",hosted=True);self.air.pump()
        self.guest.join_game(sid);self.air.pump();self.host.start_game(sid);self.air.pump()
        seed=int(sid,16)
        positions=[i for i in world_relic_slots(seed) if i not in story_positions(seed)[1]][:2]
        self.air.frames.clear()
        first=self.guest.play_wayfarer(sid,"east")
        self.assertEqual(first["radio"],"local")
        self.assertFalse(self.air.frames)
        local_walk(self.guest,sid,positions[0])
        self.guest.explore_wayfarer(sid,"search")  # existing local-only API
        self.assertEqual(self.guest.session(sid)["view"]["pending_count"],1)
        self.assertFalse(self.air.frames)
        local_walk(self.guest,sid,positions[1])
        result=self.guest.play_wayfarer(sid,"search")
        self.assertEqual(result["radio"],"staged")
        self.assertEqual(result["pending_count"],2)
        self.assertFalse(result["will_transmit"])
        self.assertFalse(self.air.frames)
        # The pending batch stays local until an explicit RF-marked action.
        self.assertTrue(self.guest.preview_wayfarer(sid,"camp")["will_transmit"])
        self.assertFalse(self.guest.preview_wayfarer(sid,"east")["will_transmit"])
        result=self.guest.play_wayfarer(sid,"camp")
        self.assertEqual(result["radio"],"queued")
        self.assertEqual(result["shared_batch"]["events"],2)
        # One logical ACTION with two unique-world claims, not two separate
        # check-ins or any RF for the walking/journaling.
        kinds=[packet.kind for packet in self.air.frames]
        self.assertEqual(kinds.count(Kind.ACTION),1)
        self.air.pump()
        shared=self.guest.registry.by_id(18).decode_state(self.guest.session(sid)["state"])
        self.assertEqual(shared["scores"],[0,2])
        self.assertEqual(self.host.session(sid)["state"],self.guest.session(sid)["state"])
        self.assertEqual(self.guest.session(sid)["view"]["pending_count"],0)

    def test_third_discovery_triggers_exactly_one_marked_batch(self):
        sid=self.host.create_game("wayfarer",hosted=True);self.air.pump()
        self.guest.join_game(sid);self.air.pump();self.host.start_game(sid);self.air.pump()
        seed=int(sid,16)
        positions=[i for i in world_relic_slots(seed) if i not in story_positions(seed)[1]][:3]
        self.assertEqual(len(positions),3)
        self.air.frames.clear()
        for count,position in enumerate(positions,1):
            local_walk(self.guest,sid,position)
            predicted=self.guest.preview_wayfarer(sid,"search")
            self.assertEqual(predicted["will_transmit"],count==3)
            report=self.guest.play_wayfarer(sid,"search")
            self.assertEqual(report["will_transmit"],count==3)
            self.assertEqual(report["radio"],"queued" if count==3 else "staged")
            self.assertEqual(sum(p.kind==Kind.ACTION for p in self.air.frames),
                             1 if count==3 else 0)
        self.assertEqual(report["shared_batch"]["events"],3)
        self.air.pump()
        shared=self.guest.registry.by_id(18).decode_state(self.guest.session(sid)["state"])
        self.assertEqual(shared["scores"],[0,3])
        self.assertEqual(self.host.session(sid)["state"],self.guest.session(sid)["state"])

    def test_full_offline_queue_never_transmits_on_movement_or_preview(self):
        sid=self.host.create_game("wayfarer",hosted=True);self.air.pump()
        self.guest.join_game(sid);self.air.pump();self.host.start_game(sid);self.air.pump()
        seed=int(sid,16)
        positions=[i for i in world_relic_slots(seed) if i not in story_positions(seed)[1]][:3]
        self.air.frames.clear()
        self.guest.set_tx_enabled(False)
        for room in positions:
            local_walk(self.guest,sid,room)
            self.assertEqual(self.guest.play_wayfarer(sid,"search")["radio"],"saved_offline")
        self.assertEqual(self.guest.session(sid)["view"]["pending_count"],3)
        self.assertEqual(self.air.frames,[])
        self.guest.set_tx_enabled(True)
        # Neither travel nor passive previews should flush a full batch.
        current=positions[-1]
        x=current%16
        move="west" if x else "east"
        self.assertFalse(self.guest.preview_wayfarer(sid,move)["will_transmit"])
        self.assertFalse(self.guest.preview_wayfarer(sid,"look")["will_transmit"])
        self.assertEqual(self.guest.play_wayfarer(sid,move)["radio"],"staged")
        self.assertEqual(self.air.frames,[])
        self.assertTrue(self.guest.preview_wayfarer(sid,"camp")["will_transmit"])
        self.assertEqual(self.guest.play_wayfarer(sid,"camp")["radio"],"queued")
        self.assertEqual(sum(p.kind==Kind.ACTION for p in self.air.frames),1)
        self.air.pump()
        self.assertEqual(self.guest.session(sid)["view"]["pending_count"],0)

    def test_play_while_tx_off_saves_locally_then_next_search_can_share(self):
        sid=self.host.create_game("wayfarer",hosted=True);self.air.pump()
        self.guest.join_game(sid);self.air.pump();self.host.start_game(sid);self.air.pump()
        seed=int(sid,16)
        target=next(i for i in world_relic_slots(seed) if i not in story_positions(seed)[1])
        self.air.frames.clear()
        self.guest.set_tx_enabled(False)
        local_walk(self.guest,sid,target)
        result=self.guest.play_wayfarer(sid,"search")
        self.assertEqual(result["radio"],"saved_offline")
        self.assertEqual(result["pending_count"],1)
        self.assertEqual(self.air.frames,[])
        self.guest.set_tx_enabled(True)
        result=self.guest.play_wayfarer(sid,"search") # still only staged
        self.assertEqual(result["radio"],"staged")
        self.assertEqual(result["new_events"],0)
        self.assertFalse(self.air.frames)
        self.assertTrue(self.guest.preview_wayfarer(sid,"camp")["will_transmit"])
        result=self.guest.play_wayfarer(sid,"camp")
        self.assertEqual(result["radio"],"queued")
        self.assertEqual(result["shared_batch"]["events"],1)
        self.air.pump()
        self.assertEqual(self.guest.session(sid)["view"]["pending_count"],0)

    def test_offline_progress_queued_locally_across_database_reopen(self):
        sid=self.host.create_game("wayfarer",hosted=True);self.air.pump()
        self.guest.join_game(sid);self.air.pump();self.host.start_game(sid);self.air.pump()
        seed=int(sid,16)
        target=next(room for room in world_relic_slots(seed) if room not in story_positions(seed)[1])
        self.air.frames.clear()
        local_walk(self.guest,sid,target)
        self.guest.explore_wayfarer(sid,"search")
        self.assertFalse(self.air.frames)
        before=self.guest.session(sid)["state"]
        self.assertEqual(self.guest.session(sid)["view"]["location"],target)
        self.assertEqual(self.guest.session(sid)["view"]["pending_count"],1)
        store=SessionStore(Path(self.directory.name)/"guest.sqlite3")
        try:
            local=store.load_wayfarer_local(sid,self.guest.callsign)
            self.assertEqual(local["position"],target)
            self.assertEqual(local["events"],[(0,target)])
        finally:
            store.close()
        self.assertEqual(self.guest.session(sid)["state"],before)
        self.assertEqual(self.host.session(sid)["state"],before)
        self.guest.checkin_wayfarer(sid);self.air.pump()
        self.assertEqual(self.host.session(sid)["state"],self.guest.session(sid)["state"])
        self.assertEqual(self.guest.session(sid)["view"]["pending_count"],0)

    def test_concurrent_claims_rebase_and_dependent_vault(self):
        sid=self.host.create_game("wayfarer",hosted=True);self.air.pump()
        self.guest.join_game(sid);self.air.pump();self.host.start_game(sid);self.air.pump()
        seed=int(sid,16)
        key_room=story_positions(seed)[0][0]
        vault_room=story_positions(seed)[1][0]
        direction=("north","east","south","west")[puzzle_answer(seed,0)]
        self.air.frames.clear()
        for engine in (self.host,self.guest):
            local_walk(engine,sid,key_room)
            engine.explore_wayfarer(sid,"take sigil")
            local_walk(engine,sid,vault_room)
            engine.explore_wayfarer(sid,"answer "+direction)
        self.assertFalse(self.air.frames)
        self.assertEqual(self.host.session(sid)["view"]["pending_count"],2)
        self.guest.checkin_wayfarer(sid);self.air.pump()
        state=self.host.registry.by_id(18).decode_state(self.host.session(sid)["state"])
        self.assertEqual(state["inventory"],[0,1])
        self.assertEqual(state["gates"],1)
        self.assertEqual(self.host.session(sid)["view"]["pending_count"],0)
        self.assertIn("reconciled",self.host.session(sid)["view"]["checkin_feedback"])
        before=len(self.air.frames)
        self.assertFalse(self.host.checkin_wayfarer(sid)["transmitted"])
        self.assertEqual(len(self.air.frames),before)

    def test_stale_guest_checkin_does_not_duplicate_claim(self):
        sid=self.host.create_game("wayfarer",hosted=True);self.air.pump()
        self.guest.join_game(sid);self.air.pump();self.host.start_game(sid);self.air.pump()
        seed=int(sid,16)
        target=next(i for i in world_relic_slots(seed) if i not in story_positions(seed)[1])
        for engine in (self.host,self.guest):
            local_walk(engine,sid,target);engine.explore_wayfarer(sid,"search")
        self.air.frames.clear()
        self.guest.checkin_wayfarer(sid)  # Guest ACTION queued against revision 0.
        self.host.checkin_wayfarer(sid)   # Coordinator commits first.
        self.air.pump()                  # Guest stale action gets a snapshot.
        shared=self.host.registry.by_id(18).decode_state(self.host.session(sid)["state"])
        self.assertEqual(shared["scores"],[1,0])
        self.assertEqual(self.host.session(sid)["state"],self.guest.session(sid)["state"])
        self.assertEqual(self.guest.session(sid)["view"]["pending_count"],0)

    def test_long_exploration_completes_with_zero_rf(self):
        sid=self.host.create_game("wayfarer",hosted=True);self.air.pump()
        self.guest.join_game(sid);self.air.pump();self.host.start_game(sid);self.air.pump()
        self.air.frames.clear()
        result=self.guest.explore_wayfarer(sid,"east 15, south 15, west 15, north 15")
        self.assertEqual(result["location"],0)
        self.assertGreaterEqual(result["journal"]["explored"],60)
        self.assertEqual(self.air.frames,[])
        self.assertEqual(self.guest.session(sid)["revision"],0)
        self.assertEqual(self.host.session(sid)["revision"],0)
        self.assertFalse(self.guest.checkin_wayfarer(sid)["transmitted"])
        self.assertEqual(self.air.frames,[])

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
        sid=self.host.create_game("wayfarer",hosted=True);self.air.pump()
        self.guest.join_game(sid);self.air.pump()
        self.host.start_game(sid);self.air.pump()
        seed=int(sid,16)
        target=next(i for i in range(1,256) if world_relic_slots(seed).__contains__(i)
                    and i not in story_positions(seed)[1])
        path=['east']*(target%16)+['south']*(target//16)+['search']
        for i in range(0,len(path),8):
            self.guest.explore_wayfarer(sid,', '.join(path[i:i+8]))
        original=self.guest.session(sid)["state"]
        self.air.drop=lambda packet,radio:packet.kind==Kind.COMMIT and radio is self.guest.transport
        self.guest.checkin_wayfarer(sid);self.air.pump()
        self.assertEqual(self.guest.session(sid)["state"],original)
        self.assertGreater(self.guest.session(sid)["view"]["pending_count"],0)
        self.air.drop=None
        self.guest.request_sync(sid);self.air.pump()
        self.assertEqual(self.guest.session(sid)["state"],self.host.session(sid)["state"])
        self.assertEqual(self.guest.session(sid)["view"]["pending_count"],0)

    def test_session_id_is_seed_and_compact_expeditions_converge(self):
        sid=self.host.create_game("wayfarer",hosted=True);self.air.pump()
        self.guest.join_game(sid);self.air.pump()
        self.host.start_game(sid);self.air.pump()
        game=self.host.registry.by_key("wayfarer")
        self.assertEqual(game.decode_state(self.host.session(sid)["state"])["seed"],int(sid,16))
        seed=int(sid,16)
        target=next(i for i in range(1,256) if world_relic_slots(seed).__contains__(i)
                    and i not in story_positions(seed)[1])
        path=['east']*(target%16)+['south']*(target//16)+['search']
        self.air.frames.clear()
        for engine in (self.host,self.guest):
            for i in range(0,len(path),8):engine.explore_wayfarer(sid,', '.join(path[i:i+8]))
        self.assertFalse(self.air.frames,"local movement must not send any RF")
        self.assertEqual(self.host.session(sid)["revision"],0)
        result=self.guest.checkin_wayfarer(sid);self.air.pump()
        self.assertTrue(result["transmitted"])
        self.assertEqual(result["bytes"],3)
        self.assertEqual(self.host.session(sid)["state"],self.guest.session(sid)["state"])
        self.assertEqual(game.decode_state(self.host.session(sid)["state"])["scores"],[0,1])
        before=len(self.air.frames)
        dropped=self.host.checkin_wayfarer(sid)
        self.assertFalse(dropped["transmitted"])
        self.assertEqual(len(self.air.frames),before)
        self.assertEqual(self.host.session(sid)["view"]["pending_count"],0)
        self.assertEqual(self.guest.session(sid)["view"]["pending_count"],0)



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

    def test_web_play_action_batches_discoveries_without_separate_checkin(self):
        import json
        import os
        from unittest.mock import patch
        from radio_arcade.settings import Settings
        from radio_arcade.web import WebController
        with tempfile.TemporaryDirectory() as directory, patch.dict(
                os.environ, {"RADIO_ARCADE_HOME": directory}):
            controller=WebController(Settings(callsign="N0AAA",transport="practice"))
            try:
                status,created=controller.dispatch("POST","/api/command",json.dumps({
                    "command":"create_game","game":"wayfarer"}).encode())
                self.assertEqual(status,200)
                sid=created["session_id"]
                seed=int(sid,16)
                target=next(i for i in world_relic_slots(seed)
                            if i not in story_positions(seed)[1])
                x,y=target%16,target//16
                route=([f"east {x}"] if x else [])+([f"south {y}"] if y else [])
                if route:
                    status,walk=controller.dispatch("POST","/api/command",json.dumps({
                        "command":"play_wayfarer","session_id":sid,
                        "text":", ".join(route)}).encode())
                    self.assertEqual(status,200)
                    self.assertEqual(walk["exploration"]["radio"],"local")
                status,found=controller.dispatch("POST","/api/command",json.dumps({
                    "command":"play_wayfarer","session_id":sid,
                    "text":"search"}).encode())
                self.assertEqual(status,200)
                self.assertEqual(found["exploration"]["radio"],"staged")
                self.assertEqual(found["exploration"]["pending_count"],1)
                status,preview=controller.dispatch("POST","/api/command",json.dumps({
                    "command":"preview_wayfarer","session_id":sid,"text":"search"}).encode())
                self.assertEqual(status,200)
                self.assertFalse(preview["preview"]["will_transmit"])
                status,preview=controller.dispatch("POST","/api/command",json.dumps({
                    "command":"preview_wayfarer","session_id":sid,"text":"camp"}).encode())
                self.assertEqual(status,200)
                self.assertTrue(preview["preview"]["will_transmit"])
                status,camped=controller.dispatch("POST","/api/command",json.dumps({
                    "command":"play_wayfarer","session_id":sid,"text":"camp"}).encode())
                self.assertEqual(status,200)
                self.assertEqual(camped["exploration"]["radio"],"queued")
                self.assertTrue(camped["exploration"]["shared_batch"]["transmitted"])
            finally:
                controller.close()

    def test_no_tx_web_session_allows_local_explore_but_blocks_checkin(self):
        import json
        from radio_arcade.settings import Settings
        from radio_arcade.web import WebController
        sid = None
        directory=tempfile.TemporaryDirectory()
        air=Air()
        engine=ArcadeService("N0AAA",air.station(),SessionStore(Path(directory.name)/"engine.db"))
        ui=WebController(Settings(callsign="N0AAA",transport="broadcast",tx_enabled=False),
                         service_factory=lambda _:engine)
        try:
            sid=engine.create_game("wayfarer",hosted=True)
            engine.start_game(sid)
            air.frames.clear()
            status,reply=ui.dispatch("POST","/api/command",json.dumps({
                "command":"explore_wayfarer","session_id":sid,"text":"east 2, search"}).encode())
            self.assertEqual(status,200)
            self.assertEqual(reply["session"]["view"]["location"],2)
            self.assertEqual(air.frames,[])
            status,play=ui.dispatch("POST","/api/command",json.dumps({
                "command":"play_wayfarer","session_id":sid,"text":"search"}).encode())
            self.assertEqual(status,200)
            # This seeded room may or may not contain a relic. Either
            # result must remain strictly local with TX disabled.
            self.assertEqual(play["exploration"]["radio"],
                             "saved_offline" if play["exploration"]["pending_count"] else "local")
            self.assertEqual(air.frames,[])
            status,reply=ui.dispatch("POST","/api/command",json.dumps({
                "command":"checkin_wayfarer","session_id":sid}).encode())
            self.assertEqual(status,400)
        finally:
            ui.close()
            engine.close()
            directory.cleanup()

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
                    "command": "explore_wayfarer", "session_id": sid,
                    "text": "east 2, search"}).encode())
                self.assertEqual(status, 200)
                self.assertEqual(reply["session"]["revision"], 0)
                self.assertEqual(reply["session"]["view"]["location"], 2)
                self.assertTrue(reply["ok"])
            finally:
                controller.close()


if __name__ == "__main__":
    unittest.main()
