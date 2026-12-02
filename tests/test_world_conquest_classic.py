"""Version-3 classic-seeded Risk mechanics without changing v1/v2 RF rules."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from radio_arcade.games.world_conquest import (WorldConquestGame,CLASSIC_VERSION,
    _trade_value, valid_card_sets, TRADE_CARDS,ROLL_ONCE,NEUTRAL)
from radio_arcade.games.world_geo import TERRITORIES
from radio_arcade.wire import Kind,Packet,encode_roster_state
from radio_arcade.ragtime_short import compact_game_packet,expand_game_packet
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from tests.test_hosted import Air

class ClassicRules(unittest.TestCase):
    def setUp(self):
        self.game=WorldConquestGame()
        self.players=("AG7SU","N0AAA")
        self.s=self.game.initial_from_rng(self.players,0xC0A57,rules="classic")

    def test_seeding_budgets_and_compact_reconstructable_start(self):
        for count,budget in ((2,40),(3,35),(4,30),(5,25),(6,20)):
            players=tuple(f"N0{i}AA" for i in range(count))
            a=self.game.initial_from_rng(players,12345,rules="classic")
            packed=self.game.encode_state(a)
            self.assertEqual(a,self.game.decode_state(packed))
            self.assertLessEqual(len(packed),96)
            for seat in range(count):
                self.assertEqual(sum(num for num,owner in zip(a["armies"],a["owner"]) if owner==seat),budget)
            if count==2:
                self.assertEqual(sum(o==NEUTRAL for o in a["owner"]),14)
                self.assertEqual(sum(num for num,o in zip(a["armies"],a["owner"]) if o==NEUTRAL),40)
            else:
                self.assertNotIn(NEUTRAL,a["owner"])
            pkt=Packet(17,Kind.START,0x123456780001,0,0,players[0],players[1],
                       encode_roster_state(players,packed))
            if count==2:
                short=compact_game_packet(pkt)
                self.assertEqual(len(short),17)
                self.assertEqual(expand_game_packet(short, sender=players[0],recipient=players[1]),pkt)
            self.assertEqual(a,self.game.initial_from_rng(players,12345,rules="classic"))
        original=self.game.initial_from_rng(self.players,12345)
        self.assertEqual(original["version"],2)
        self.assertEqual(len(self.game.encode_state(original)),53)

    def prepare_battle(self,source_armies=10,target_armies=1):
        s=self.game.decode_state(self.game.encode_state(self.s))
        src=next(i for i,t in enumerate(TERRITORIES) if s["owner"][i]==0
                 and any(s["owner"][j]!=0 for j in t.adjacent))
        dst=next(j for j in TERRITORIES[src].adjacent if s["owner"][j]!=0)
        s["phase"]="attack";s["remaining"]=0
        s["armies"][src]=source_armies;s["armies"][dst]=target_armies
        return s,src,dst

    def test_last_dice_minimum_occupancy_is_enforced_only_in_v3(self):
        s,a,b=self.prepare_battle(4,1)
        with patch('radio_arcade.games.world_conquest._die',side_effect=[6,6,6,1]):
            with self.assertRaisesRegex(ValueError,'last attack dice'):
                self.game.apply_action(s,self.players,self.players[0],bytes((ROLL_ONCE,a,b,3,1)))
        with patch('radio_arcade.games.world_conquest._die',side_effect=[6,6,6,1]):
            nxt=self.game.apply_action(s,self.players,self.players[0],bytes((ROLL_ONCE,a,b,3,3)))
        self.assertEqual(nxt["armies"][a],1)
        self.assertEqual(nxt["armies"][b],3)
        self.assertTrue(nxt["captured"])
        self.assertEqual(self.game.decode_state(self.game.encode_state(nxt)),nxt)
        with self.assertRaisesRegex(ValueError,'invalid attack dice'):
            self.game.apply_action(self.prepare_battle(3,1)[0],self.players,self.players[0],bytes((ROLL_ONCE,a,b,3,0)))
        # Legacy v2 remains able to request 3 and automatically rolls only 2.
        old=self.game.initial_from_rng(self.players,0xC0A57)
        old['phase']='attack';old['remaining']=0
        old['armies'][a]=3;old['armies'][b]=1
        with patch('radio_arcade.games.world_conquest._die',side_effect=[6,6,1]):
            self.game.apply_action(old,self.players,self.players[0],bytes((ROLL_ONCE,a,b,3,1)))

    def test_neutral_remains_when_human_opponent_eliminated(self):
        s,a,b=self.prepare_battle(4,1)
        s["owner"]=[NEUTRAL]*42
        s["owner"][a]=0;s["owner"][b]=1
        s["turn"]=0
        with patch('radio_arcade.games.world_conquest._die',side_effect=[6,6,6,1]):
            nxt=self.game.apply_action(s,self.players,self.players[0],bytes((ROLL_ONCE,a,b,3,0)))
        self.assertTrue(nxt["finished"])
        self.assertEqual(nxt["winner"],0)
        self.assertIn(NEUTRAL,nxt["owner"])
        self.assertEqual(nxt,self.game.decode_state(self.game.encode_state(nxt)))

    def test_cards_are_dealt_once_per_conquering_turn_and_traded(self):
        s,a,b=self.prepare_battle(20,1)
        with patch('radio_arcade.games.world_conquest._die',side_effect=[6,6,6,1]):
            s=self.game.apply_action(s,self.players,self.players[0],bytes((ROLL_ONCE,a,b,3,0)))
        s=self.game.apply_action(s,self.players,self.players[0],b'\x30')
        s=self.game.apply_action(s,self.players,self.players[0],b'\x41')
        self.assertEqual(s['hands'][0].bit_count(),1)
        self.assertFalse(s['captured'])
        self.assertEqual(self.game.decode_state(self.game.encode_state(s)),s)
        # Set a deterministic legal trio (0,3,6 are same unit icon).
        s['hands'][1]=(1<<0)|(1<<3)|(1<<6)
        s['turn']=1;s['phase']='reinforce';s['remaining']=3
        before=s['armies'][0]
        self.assertIn((0,3,6),valid_card_sets(s['hands'][1]))
        traded=self.game.apply_action(s,self.players,self.players[1],bytes((TRADE_CARDS,0,3,6)))
        self.assertEqual(traded['remaining'],7)
        self.assertEqual(traded['trades'],1)
        self.assertEqual(traded['hands'][1],0)
        self.assertEqual(traded,self.game.decode_state(self.game.encode_state(traded)))
        self.assertEqual([_trade_value(i) for i in range(8)],[4,6,8,10,12,15,20,25])
        forced=self.game.decode_state(self.game.encode_state(s))
        forced['hands'][1]=sum(1<<i for i in (0,1,2,3,4))
        with self.assertRaisesRegex(ValueError,'trade Risk cards'):
            self.game.apply_action(forced,self.players,self.players[1],bytes((0x10,forced['owner'].index(1))))
        self.assertEqual(forced,self.game.decode_state(self.game.encode_state(forced)))

    def test_classic_fortification_requires_adjacent_territory(self):
        s=self.game.initial_from_rng(self.players,42,rules='classic')
        s['owner']=[0]*42;s['owner'][41]=1
        s['armies']=[3]*42
        s['phase']='fortify';s['remaining']=0;s['turn']=0
        # Alaska (0) to Eastern US (7) is connected via Alberta (3)
        # and Western US (6), but is not directly adjacent.
        self.assertNotIn(7,TERRITORIES[0].adjacent)
        with self.assertRaisesRegex(ValueError,'invalid connected fortification'):
            self.game.apply_action(s,self.players,self.players[0],bytes([0x40,0,7,1]))
        a=self.game.apply_action(s,self.players,self.players[0],bytes([0x40,0,3,1]))
        self.assertEqual(a['phase'],'reinforce')
        legacy=self.game.initial_from_rng(self.players,42)
        legacy['owner']=s['owner'][:];legacy['armies']=s['armies'][:]
        legacy['phase']='fortify';legacy['remaining']=0
        legacy_ok=self.game.apply_action(legacy,self.players,self.players[0],bytes([0x40,0,7,1]))
        self.assertEqual(legacy_ok['phase'],'reinforce')

    def test_classic_start_and_incremental_actions_converge_over_air(self):
        with tempfile.TemporaryDirectory() as tmp:
            air=Air()
            nodes=[ArcadeService(call,air.station(),SessionStore(Path(tmp)/f'{i}.db'))
                   for i,call in enumerate(self.players)]
            host,peer=nodes
            try:
                sid=host.create_game(17,self.players[1],options={'rules':'classic'})
                air.pump();peer.accept_invite(sid);air.pump()
                if host.session(sid)['status']=='lobby':
                    host.start_game(sid);air.pump()
                self.assertEqual(host.session(sid)['state'],peer.session(sid)['state'])
                state=self.game.decode_state(host.session(sid)['state'])
                self.assertEqual(state['version'],CLASSIC_VERSION)
                reg=state['owner'].index(0)
                host.legal_action(sid,bytes((0x12,reg,1)));air.pump()
                self.assertEqual(host.session(sid)['state'],peer.session(sid)['state'])
                self.assertEqual(host.session(sid)['revision'],1)
            finally:
                for n in nodes:n.close()

if __name__=='__main__':unittest.main()
