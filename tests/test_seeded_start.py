"""New Ragtime START must reconstruct precisely, or fall back safely."""
import unittest
from radio_arcade.games.base import builtin_registry
from radio_arcade.games.table_games import PokerGame
from radio_arcade.games import poker_tournament,poker_holdem
from radio_arcade.wire import Packet,Kind,encode_roster_state
from radio_arcade.ragtime_short import compact_game_packet,expand_game_packet,SEED_VERSION

PLAYERS=("AG7SU","N0AAA")
SID=0x1234567890ABCDEF


class SeededStartTests(unittest.TestCase):
    def make_packet(self,game_id,state,players=PLAYERS):
        g=builtin_registry(load_plugins=False).by_id(game_id)
        return Packet(game_id,Kind.START,SID,0,0,players[0],players[1],
                      encode_roster_state(players,g.encode_state(state)))

    def roundtrip(self,packet,expected_seeded,expected_length=None):
        wire=compact_game_packet(packet)
        self.assertIsNotNone(wire)
        self.assertEqual(wire[1]==SEED_VERSION,expected_seeded)
        if expected_length is not None:self.assertEqual(len(wire),expected_length)
        elif expected_seeded:self.assertEqual(len(wire),13)
        self.assertEqual(expand_game_packet(wire,sender=packet.source,recipient=packet.destination),packet)
        return wire

    def test_small_deterministic_games_including_uno_and_battleship(self):
        for game_id in (1,2,6,8,11,12,13,14,15,18):
            with self.subTest(game_id=game_id):
                game=builtin_registry(load_plugins=False).by_id(game_id)
                state=game.new_seeded_state(PLAYERS,SID) if game_id==18 else game.new_state(PLAYERS)
                self.roundtrip(self.make_packet(game_id,state),True)

    def test_all_poker_variants(self):
        game=PokerGame()
        for variant in ('draw','holdem','omaha'):
            for limit in (0,5,10,1):
                if variant!='draw' and limit==1:continue
                with self.subTest(variant=variant,limit=limit):
                    if variant=='draw':
                        state=game.new_session_deal(PLAYERS,SID)
                        if limit!=1:state=poker_tournament.initial(game,state,PLAYERS,limit)
                    else:state=poker_holdem.initial(PLAYERS,SID,limit,variant)
                    self.roundtrip(self.make_packet(16,state),True)

    def test_nonreproducible_state_stays_full(self):
        game=PokerGame()
        state=game.new_state(PLAYERS)
        self.roundtrip(self.make_packet(16,state),False)
        from radio_arcade.games.world_conquest import WorldConquestGame
        state=WorldConquestGame().new_state(PLAYERS)
        self.assertEqual(len(self.roundtrip(self.make_packet(17,state),True,17)),17)
        from radio_arcade.games.scorched_earth import ScorchedEarthGame
        state=ScorchedEarthGame().new_state(PLAYERS)
        self.assertEqual(len(self.roundtrip(self.make_packet(7,state),True,14)),14)
        game=builtin_registry(load_plugins=False).by_id(3)
        self.roundtrip(self.make_packet(3,game.new_state(PLAYERS)),False)

    def test_hosted_four_player_start_preserves_roster_and_has_validation(self):
        players=("AG7SU","N0AAA","K7ABC","W7XYZ")
        for game_id in (11,14,15,16,17,18):
            with self.subTest(game=game_id):
                game=builtin_registry(load_plugins=False).by_id(game_id)
                if game_id==18:state=game.new_seeded_state(players,SID)
                elif game_id==16:state=game.new_session_deal(players,SID)
                else:state=game.new_state(players)
                packet=Packet(game_id,Kind.START,SID,0,0,players[0],"*",
                    encode_roster_state(players,game.encode_state(state)))
                short=compact_game_packet(packet)
                self.assertIsNotNone(short)
                self.assertEqual(short[1],SEED_VERSION)
                self.assertLessEqual(len(short),38)
                self.assertLess(len(short),len(packet.payload))
                self.assertEqual(expand_game_packet(short,sender=players[0],recipient="*"),packet)
                for bad in (short[:-1],short+b"\x00"):
                    with self.subTest(bad=bad.hex()),self.assertRaises(ValueError):
                        expand_game_packet(bad,sender=players[0],recipient="*")

    def test_bad_seeded_start_does_not_silently_select_random_state(self):
        game=builtin_registry(load_plugins=False).by_id(15)
        packet=self.make_packet(15,game.new_state(PLAYERS))
        wire=compact_game_packet(packet)
        for bad in (wire[:-1],wire+b'\x00',wire[:-1]+b'\xff',bytes([wire[0],5])+wire[2:]):
            with self.subTest(bad=bad.hex()),self.assertRaises(ValueError):
                expand_game_packet(bad,sender=PLAYERS[0],recipient=PLAYERS[1])
        with self.assertRaises(ValueError):
            expand_game_packet(wire,sender=PLAYERS[0],recipient='*')

if __name__=='__main__':unittest.main()
