"""World Conquest v2 incremental RF decisions and deterministic recovery."""
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest

from radio_arcade.games.world_conquest import (
    WorldConquestGame, PLACE_REGION, ROLL_ONCE, _bonus)
from radio_arcade.games.world_geo import TERRITORIES
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind
from tests.test_hosted import Air
from scripts.simulate_game_turn_airtime import scenario


class WorldSteppedRules(unittest.TestCase):
    def setUp(self):
        self.game=WorldConquestGame()
        self.players=("N00AA","N01AA")
        with patch("radio_arcade.games.world_conquest.randbits",return_value=42):
            self.state=self.game.new_state(self.players)

    def test_incremental_reinforcement_commits_and_state_codec(self):
        old=self.state
        self.assertEqual(old["version"],2)
        a,b=[i for i,o in enumerate(old["owner"]) if o==0][:2]
        remaining=old["remaining"]
        first=self.game.apply_action(old,self.players,self.players[0],bytes([PLACE_REGION,a,1]))
        self.assertEqual(first["phase"],"reinforce")
        self.assertEqual(first["remaining"],remaining-1)
        self.assertEqual(first["armies"][a],old["armies"][a]+1)
        self.assertEqual(first,self.game.decode_state(self.game.encode_state(first)))
        second=self.game.apply_action(first,self.players,self.players[0],
                                      bytes([PLACE_REGION,b,remaining-1]))
        self.assertEqual(second["remaining"],0)
        self.assertEqual(second["phase"],"attack")
        self.assertEqual(second["armies"][b],old["armies"][b]+remaining-1)
        self.assertEqual(second,self.game.decode_state(self.game.encode_state(second)))
        self.assertEqual(old["remaining"],remaining)
        for bad in (bytes([PLACE_REGION,a,0]),
                    bytes([PLACE_REGION,a,remaining+1]),
                    bytes([PLACE_REGION,a]),
                    bytes([PLACE_REGION,42,1])):
            with self.assertRaises(ValueError):
                self.game.apply_action(old,self.players,self.players[0],bad)

    def test_original_complete_allocation_remains_valid(self):
        old=self.state
        a,b=[i for i,o in enumerate(old["owner"]) if o==0][:2]
        for action in (bytes([0x10,a]),bytes([0x11,a,1,b,old["remaining"]-1])):
            state=self.game.apply_action(old,self.players,self.players[0],action)
            self.assertEqual(state["phase"],"attack")
            self.assertEqual(self.game.decode_state(self.game.encode_state(state)),state)

    def test_one_roll_does_not_autofight(self):
        old=self.state.copy()
        old["owner"]=self.state["owner"][:]
        old["armies"]=self.state["armies"][:]
        src=next(i for i,t in enumerate(TERRITORIES)
                 if old["owner"][i]==0 and any(old["owner"][j]!=0 for j in t.adjacent))
        target=next(j for j in TERRITORIES[src].adjacent if old["owner"][j]!=0)
        old["phase"]="attack";old["remaining"]=0
        old["armies"][src]=50;old["armies"][target]=30
        action=bytes([ROLL_ONCE,src,target,3,0])
        after=self.game.apply_action(old,self.players,self.players[0],action)
        self.assertEqual(after["phase"],"attack")
        self.assertEqual(after["owner"][target],old["owner"][target])
        self.assertEqual(after["rng"],self.game.decode_state(self.game.encode_state(after))["rng"])
        self.assertGreater(after["armies"][src],old["armies"][src]-3)
        self.assertGreaterEqual(after["armies"][target],old["armies"][target]-2)
        self.assertNotEqual(after["rng"],old["rng"])
        full=self.game.apply_action(old,self.players,self.players[0],
                                    bytes([0x20,src,target,3,0]))
        self.assertNotEqual(after,full)
        self.assertEqual(after,self.game.apply_action(old,self.players,self.players[0],action))

    def test_partial_captures_and_legacy_v1_version_gate(self):
        old=self.state.copy()
        old["owner"]=self.state["owner"][:];old["armies"]=self.state["armies"][:]
        src=next(i for i,t in enumerate(TERRITORIES)
                 if old["owner"][i]==0 and any(old["owner"][j]!=0 for j in t.adjacent))
        target=next(j for j in TERRITORIES[src].adjacent if old["owner"][j]!=0)
        old["phase"]="attack";old["remaining"]=0
        old["armies"][src]=70;old["armies"][target]=1
        action=bytes([ROLL_ONCE,src,target,3,0])
        current=old
        for _ in range(100):
            if current["owner"][target]==0:break
            nxt=self.game.apply_action(current,self.players,self.players[0],action)
            self.assertEqual(nxt,self.game.decode_state(self.game.encode_state(nxt)))
            current=nxt
        self.assertEqual(current["owner"][target],0)
        self.assertEqual(current["phase"],"attack")

        legacy=self.state.copy();legacy["version"]=1
        encoded=self.game.encode_state(legacy)
        self.assertEqual(encoded[0],1)
        self.assertEqual(self.game.decode_state(encoded),legacy)
        with self.assertRaises(ValueError):
            self.game.apply_action(legacy,self.players,self.players[0],
                                   bytes([PLACE_REGION,legacy["owner"].index(0),1]))
        old_attack=legacy.copy()
        old_attack["phase"]="attack";old_attack["remaining"]=0
        with self.assertRaises(ValueError):
            self.game.apply_action(old_attack,self.players,self.players[0],action)
        with self.assertRaises(ValueError):
            self.game.decode_state(bytes([1])+self.game.encode_state(
                self.game.apply_action(self.state,self.players,self.players[0],
                                      bytes([PLACE_REGION,self.state["owner"].index(0),1])))[1:])

    def test_one_roll_instead_of_batch_is_same_first_exchange(self):
        old=self.state.copy()
        old["owner"]=self.state["owner"][:];old["armies"]=self.state["armies"][:]
        src=next(i for i,t in enumerate(TERRITORIES)
                 if old["owner"][i]==0 and any(old["owner"][j]!=0 for j in t.adjacent))
        target=next(j for j in TERRITORIES[src].adjacent if old["owner"][j]!=0)
        old["phase"]="attack";old["remaining"]=0
        old["armies"][src]=28;old["armies"][target]=1
        stepped=self.game.apply_action(old,self.players,self.players[0],
                                       bytes([ROLL_ONCE,src,target,3,0]))
        full=self.game.apply_action(old,self.players,self.players[0],
                                    bytes([0x20,src,target,3,0]))
        # Both encounter the same first dice; all-in-battle can run more.
        self.assertEqual(self.game.decode_state(self.game.encode_state(stepped)),stepped)
        self.assertTrue(stepped["owner"][target]==old["owner"][target]
                        or stepped["owner"][target]==0)
        self.assertEqual(full["owner"][target],0)


class WorldSteppedRadio(unittest.TestCase):
    def test_two_stations_converge_after_every_reinforcement_and_roll(self):
        with tempfile.TemporaryDirectory() as temp:
            air=Air()
            nodes=[ArcadeService(f"N0{i}AA",air.station(),
                                 SessionStore(Path(temp)/f"{i}.sqlite3"))
                   for i in range(2)]
            try:
                host,guest=nodes
                with patch("radio_arcade.games.world_conquest.randbits",return_value=42):
                    sid=host.create_game("world-conquest",peer=guest.callsign)
                    air.pump();guest.accept_invite(sid);air.pump()
                    if host.session(sid)["status"]=="lobby":
                        host.start_game(sid);air.pump()
                state=host.registry.by_id(17).decode_state(host.session(sid)["state"])
                self.assertEqual(state["version"],2)
                reg=state["owner"].index(0)
                for qty in (1,state["remaining"]-1):
                    before=len(air.frames)
                    host.legal_action(sid,bytes([PLACE_REGION,reg,qty]));air.pump()
                    self.assertEqual(host.session(sid)["state"],guest.session(sid)["state"])
                    batch=air.frames[before:]
                    self.assertEqual(sum(p.kind==Kind.COMMIT for p in batch),1)
                    self.assertFalse(any(p.kind==Kind.SNAPSHOT for p in batch))
                self.assertEqual(host.session(sid)["view"]["phase"],"attack")
                row=host.session(sid)
                regions=row["view"]["regions"]
                src=next(r["id"] for r in regions if r["owner"]==0 and r["armies"]>1
                         and any(regions[x]["owner"]!=0 for x in r["neighbors"]))
                dst=next(i for i in regions[src]["neighbors"] if regions[i]["owner"]!=0)
                before=len(air.frames)
                host.legal_action(sid,bytes([ROLL_ONCE,src,dst,3,0]));air.pump()
                self.assertEqual(host.session(sid)["state"],guest.session(sid)["state"])
                self.assertEqual(sum(p.kind==Kind.COMMIT for p in air.frames[before:]),1)
                self.assertFalse(any(p.kind==Kind.SNAPSHOT for p in air.frames[before:]))
            finally:
                for node in nodes:node.close()

    def test_real_engine_simulation_incremental_vs_batch(self):
        with patch("radio_arcade.games.world_conquest.randbits",return_value=42):
            batch=scenario("world-conquest",2,limit=80)
        with patch("radio_arcade.games.world_conquest.randbits",return_value=42):
            step=scenario("world-conquest",2,limit=80,world_steps=True)
        self.assertEqual(len(batch["moves"]),80)
        self.assertEqual(len(step["moves"]),80)
        self.assertTrue(any(m["action"].startswith("12") for m in step["moves"]))
        self.assertTrue(any(m["action"].startswith("21") for m in step["moves"]))
        self.assertTrue(all(
            any(p.kind==Kind.COMMIT for p,raw,short in move["packets"])
            for move in step["moves"]))
        self.assertFalse(any(
            p.kind==Kind.SNAPSHOT for move in step["moves"]
            for p,raw,short in move["packets"]))


if __name__=="__main__":unittest.main()
