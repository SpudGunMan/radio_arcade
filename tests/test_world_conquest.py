"""World Conquest v1 rules, codec, geography and on-air interoperability."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radio_arcade.games.base import builtin_registry
from radio_arcade.games.world_conquest import WorldConquestGame, NEUTRAL
from radio_arcade.games.world_geo import TERRITORIES, CONTINENTS, region_polygons, region_polygon_parts
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind, Packet, encode, encode_roster_state, encode_action
from tests.test_hosted import Air


class WorldRules(unittest.TestCase):
    def setUp(self):
        self.game = WorldConquestGame()
        self.players = ("AG7SU", "N0AAA", "W7BBB", "K7CCC")
        with patch("radio_arcade.games.world_conquest.randbits", return_value=0x12345678):
            self.initial = self.game.new_state(self.players)

    def test_stable_geography_and_local_geojson(self):
        self.assertEqual(len(TERRITORIES), 42)
        self.assertEqual(len(CONTINENTS), 6)
        for i, territory in enumerate(TERRITORIES):
            self.assertTrue(territory.adjacent, i)
            for j in territory.adjacent:
                self.assertIn(i, TERRITORIES[j].adjacent)
        self.assertEqual(len(region_polygons()), 42)
        for polygon in region_polygons():
            self.assertEqual(polygon[0], polygon[-1])
            self.assertGreaterEqual(len(polygon), 4)

    def test_coastal_polygons_have_islands_and_no_wire_geometry(self):
        from math import isfinite
        shapes=region_polygon_parts()
        self.assertEqual(len(shapes),42)
        self.assertGreater(sum(len(parts) for parts in shapes),100)
        # Japan/Indonesia should look like islands, not one giant pentagon.
        self.assertGreaterEqual(len(shapes[32]),3)
        self.assertGreaterEqual(len(shapes[38]),5)
        for i,parts in enumerate(shapes):
            self.assertEqual(parts[0],region_polygons()[i])
            for ring in parts:
                self.assertGreaterEqual(len(ring),4)
                self.assertEqual(ring[0],ring[-1])
                for lon,lat in ring:
                    self.assertTrue(isfinite(lon) and isfinite(lat))
                    self.assertTrue(-180<=lon<=180 and -59<=lat<=86)
        with patch("radio_arcade.games.world_conquest.randbits",return_value=42):
            state=self.game.new_state(self.players)
        view=self.game.view_model(state,self.players)
        self.assertEqual(sum(len(r["polygons"]) for r in view["regions"]),
                         sum(len(parts) for parts in shapes))
        self.assertEqual(len(self.game.encode_state(state)),53)

    def test_initial_sizes_and_exact_roundtrips(self):
        for n in range(2, 7):
            players = self.players[:n] if n<=4 else tuple("PLAYER"+str(i) for i in range(n))
            with patch("radio_arcade.games.world_conquest.randbits", return_value=12345):
                state = self.game.new_state(players)
            self.assertEqual(state["n"], n)
            self.assertEqual(len(self.game.encode_state(state)), 53)
            self.assertEqual(self.game.decode_state(self.game.encode_state(state)), state)
            self.assertEqual(len(self.game.view_model(state,players)["regions"]),42)
            self.assertGreaterEqual(state["remaining"],3)
            self.assertLessEqual(len(encode(Packet(17,Kind.START,1,1,0,players[0],"*",
                                               encode_roster_state(players,self.game.encode_state(state))))),240)

    def test_reinforce_phase_and_rotation(self):
        s=self.initial
        a=s["owner"].index(0)
        b=self.game.apply_action(s,self.players,self.players[0],bytes((0x10,a)))
        self.assertEqual(b["phase"],"attack")
        self.assertEqual(b["armies"][a]-s["armies"][a],s["remaining"])
        self.assertEqual(self.game.decode_state(self.game.encode_state(b)),b)
        with self.assertRaises(ValueError):
            self.game.apply_action(b,self.players,self.players[0],bytes((0x10,a)))
        b=self.game.apply_action(b,self.players,self.players[0],b"\x30")
        self.assertEqual(b["phase"],"fortify")
        b=self.game.apply_action(b,self.players,self.players[0],b"\x41")
        self.assertEqual(b["turn"],1)
        self.assertEqual(b["phase"],"reinforce")
        self.assertEqual(self.game.decode_state(self.game.encode_state(b)),b)

    def test_atomic_multi_region_allocation(self):
        s=self.initial
        a,b=[i for i,o in enumerate(s["owner"]) if o==0][:2]
        all_count=s["remaining"]
        out=self.game.apply_action(s,self.players,self.players[0],
                                    bytes((0x11,a,1,b,all_count-1)))
        self.assertEqual(out["phase"],"attack")
        self.assertEqual(out["armies"][a],s["armies"][a]+1)
        self.assertEqual(out["armies"][b],s["armies"][b]+all_count-1)
        with self.assertRaises(ValueError):
            self.game.apply_action(s,self.players,self.players[0],bytes((0x11,a,1,b,1)))
        with self.assertRaises(ValueError):
            self.game.apply_action(s,self.players,self.players[0],bytes((0x11,a,2,a,1)))

    def test_all_dice_are_reproducible_and_capture(self):
        s=self.initial.copy()
        s["owner"]=self.initial["owner"][:]
        s["armies"]=self.initial["armies"][:]
        source=next(i for i,t in enumerate(TERRITORIES) if s["owner"][i]==0
                    and any(s["owner"][j]!=0 for j in t.adjacent))
        target=next(j for j in TERRITORIES[source].adjacent if s["owner"][j]!=0)
        s["phase"]="attack";s["remaining"]=0
        s["armies"][source]=80
        s["armies"][target]=1
        action=bytes((0x20,source,target,3,0))
        fresh=self.game.decode_state(self.game.encode_state(s))
        left=self.game.apply_action(s,self.players,self.players[0],action)
        right=self.game.apply_action(fresh,self.players,self.players[0],action)
        self.assertEqual(left,right)
        self.assertEqual(left["owner"][target],0)
        self.assertEqual(left["armies"][source],1)
        self.assertGreater(left["armies"][target],1)
        self.assertEqual(self.game.decode_state(self.game.encode_state(left)),left)
        self.assertEqual(s["owner"][target],self.initial["owner"][target])
        self.assertLessEqual(len(action),5)

    def test_reject_illegal_attacks(self):
        s=self.initial.copy()
        s["phase"]="attack";s["remaining"]=0
        friendly=s["owner"].index(0)
        non_neighbor=next(i for i in range(42) if i not in TERRITORIES[friendly].adjacent)
        for action in (bytes((0x20,friendly,non_neighbor,3,0)),
                       bytes((0x20,friendly,friendly,3,0)),
                       bytes((0x20,friendly,255,3,0)),
                       bytes((0x20,friendly,0,0,0)),
                       bytes((0x20,friendly,0,4,0)),
                       b"\x20"):
            with self.assertRaises(ValueError, msg=action.hex()):
                self.game.apply_action(s,self.players,self.players[0],action)

    def test_fortification_requires_connected_owned_path(self):
        s=self.initial.copy()
        s["phase"]="fortify";s["remaining"]=0
        a=next(i for i,t in enumerate(TERRITORIES) if s["owner"][i]==0
               and any(s["owner"][j]==0 for j in t.adjacent))
        b=next(j for j in TERRITORIES[a].adjacent if s["owner"][j]==0)
        s["armies"]=s["armies"][:]
        s["armies"][a]=10
        out=self.game.apply_action(s,self.players,self.players[0],bytes((0x40,a,b,2)))
        self.assertEqual(out["armies"][a],8)
        self.assertEqual(out["armies"][b],s["armies"][b]+2)
        self.assertEqual(out["turn"],1)
        with self.assertRaises(ValueError):
            self.game.apply_action(s,self.players,self.players[0],bytes((0x40,a,b,10)))

    def test_overflow_exact_and_malformed_snapshots(self):
        s=self.initial.copy()
        s["phase"]="attack";s["remaining"]=0
        s["armies"]=s["armies"][:]
        slots=[i for i,o in enumerate(s["owner"]) if o==0]
        for i,v in zip(slots,(30,31,127,65535)):
            s["armies"][i]=v
        packed=self.game.encode_state(s)
        self.assertLess(len(packed),70)
        self.assertEqual(self.game.decode_state(packed),s)
        for corrupt in (packed[:-1],packed+b"\x00",bytes((255,))+packed[1:],
                        packed[:11]+b"\xe0"+packed[12:]):
            with self.assertRaises(ValueError):
                self.game.decode_state(corrupt)

    def test_compact_seat_limit_uses_full_wire_for_six_players(self):
        air=Air()
        svc=ArcadeService("N0AAA",air.station(),SessionStore(":memory:"),compact_turns=True)
        try:
            six=tuple("N0AA"+str(i) for i in range(6))
            row=svc._new_session(17,"N0AAA",list(six),[],"active",True)
            pkt=Packet(17,Kind.COMMIT,int(row["id"],16),1,1,"N0AAA","*",
                       encode_action(six[5],b"\x30"))
            self.assertIsNone(svc._compact_packet(pkt))
        finally:
            svc.close()


class WorldHosted(unittest.TestCase):
    def test_six_station_broadcast_start_reinforcement_and_recovery(self):
        directory=tempfile.TemporaryDirectory()
        air=Air()
        engines=[ArcadeService("N0"+chr(65+i)*3,air.station(),
                               SessionStore(Path(directory.name)/("%d.db"%i))) for i in range(6)]
        try:
            dealer=engines[0]
            sid=dealer.create_game("world-conquest",hosted=True)
            air.pump()
            for guest in engines[1:]:
                guest.join_game(sid);air.pump()
            dealer.start_game(sid);air.pump()
            self.assertEqual(len(dealer.session(sid)["players"]),6)
            state=dealer.registry.by_id(17).decode_state(dealer.session(sid)["state"])
            self.assertEqual(len(dealer.session(sid)["state"]),53)
            first=state["owner"].index(0)
            dealer.legal_action(sid,bytes((0x10,first)));air.pump()
            dealer.legal_action(sid,b"\x30");air.pump()
            dealer.legal_action(sid,b"\x41");air.pump()
            turn=engines[1]
            state=dealer.registry.by_id(17).decode_state(dealer.session(sid)["state"])
            second=state["owner"].index(1)
            turn.legal_action(sid,bytes((0x10,second)));air.pump()
            self.assertEqual(len({engine.session(sid)["state"] for engine in engines}),1)
            self.assertTrue(all(engine.session(sid)["revision"]==4 for engine in engines))
            engines[5].request_sync(sid);air.pump()
            self.assertEqual(dealer.session(sid)["state"],engines[5].session(sid)["state"])
        finally:
            for engine in engines: engine.close()
            directory.cleanup()


class WorldWeb(unittest.TestCase):
    def test_practice_api_exposes_map_scores_and_commits_reinforcement(self):
        import os
        from unittest.mock import patch
        from radio_arcade.settings import Settings
        from radio_arcade.web import WebController
        with tempfile.TemporaryDirectory() as directory, patch.dict(
                os.environ, {"RADIO_ARCADE_HOME": directory}):
            controller = WebController(Settings(callsign="PLAYER",transport="practice"))
            try:
                status, result = controller.dispatch("POST","/api/command",
                    json.dumps({"command":"create_game","game":"world-conquest"}).encode())
                self.assertEqual(status,200)
                sid = result["session_id"]
                session = result["session"]
                self.assertEqual(session["view"]["kind"],"world-conquest")
                self.assertEqual(len(session["view"]["regions"]),42)
                self.assertEqual(session["scoreboard"]["entries"][0]["unit"],"REGIONS")
                self.assertEqual(session["current_player"],"PLAYER")
                own = next(r for r in session["view"]["regions"] if r["owner"]==0)
                status, result = controller.dispatch("POST","/api/command",
                    json.dumps({"command":"legal_action","session_id":sid,
                                "action":bytes((0x10,own["id"])).hex()}).encode())
                self.assertEqual(status,200)
                self.assertEqual(result["session"]["view"]["phase"],"attack")
                self.assertEqual(result["session"]["revision"],1)
            finally:
                controller.close()


if __name__ == "__main__":
    unittest.main()
