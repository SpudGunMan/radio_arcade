import random
import tempfile
import os
import unittest
from unittest.mock import patch

from radio_arcade.games.table_games import PokerGame
from radio_arcade.games import poker_tournament as t

class TournamentTests(unittest.TestCase):
    players=("N0AAA","N0BBB")
    game=PokerGame()

    def start(self,code=32,seed=42):
        s=self.game.new_session_deal(self.players,seed)
        return self.move(s,code)

    def move(self,s,code):
        g=self.game
        result=g.apply_action(s,self.players,g.current_player(s,self.players),bytes([code]))
        encoded=g.encode_state(result)
        self.assertEqual(g.decode_state(encoded),result)
        if "limit" in result:
            self.assertEqual(len(encoded),77)
            self.assertEqual(sum(result["stacks"])+result["pot"],200)
            self.assertEqual(sorted(encoded[25:]),list(range(52)))
        return result

    def play_checkdown(self,limit):
        s=self.start({5:32,10:33}[limit])
        while not s["finished"]:
            s=self.move(s, t.NEXT if s["phase"]=="between" else 0 if s["phase"]=="draw" else t.CHECK_CALL)
        self.assertEqual(s["hand"],limit)
        self.assertEqual(sum(s["stacks"]),200)
        return s

    def test_five_and_ten_hands(self):
        for limit in (5,10): self.play_checkdown(limit)

    def test_raise_call_fold(self):
        s=self.start()
        s=self.move(s,t.BET10)
        self.assertEqual(s["pot"],20)
        s=self.move(s,t.BET20)
        self.assertEqual(s["pot"],50)
        s=self.move(s,t.CHECK_CALL)
        self.assertEqual(s["phase"],"draw")
        self.assertEqual(s["pot"],70)
        s=self.move(s,1);s=self.move(s,2)
        self.assertEqual(s["phase"],"postbet")
        s=self.move(s,t.BET5);s=self.move(s,t.FOLD)
        self.assertEqual(s["phase"],"between")
        self.assertEqual(s["stacks"],[135,65])
        self.assertTrue(s["folded"])
        old_hands=s["hands"];s=self.move(s,t.NEXT)
        self.assertNotEqual(old_hands,s["hands"])
        self.assertEqual(s["turn"],1)

    def test_unlimited_all_in_call(self):
        s=self.start(34);s=self.move(s,t.ALL_IN)
        self.assertEqual(s["stacks"],[0,95])
        s=self.move(s,t.CHECK_CALL)
        self.assertEqual(s["stacks"],[0,0])
        s=self.move(s,0);s=self.move(s,0)
        if s["last_winner"]>=0:
            self.assertTrue(s["finished"])
            self.assertIn(0,s["stacks"])
        else:
            self.assertEqual(s["stacks"],[100,100])
            self.assertEqual(s["phase"],"between")

    def test_random_legal_actions_roundtrip_and_chip_conservation(self):
        rng=random.Random(42)
        for seed in range(40):
            s=self.start(rng.choice([32,33,34]),seed)
            for _ in range(160):
                if s["finished"]:break
                if s["phase"]=="draw": code=rng.choice([i for i in range(32) if i.bit_count()<=3])
                else: code=rng.choice(t.choices(s))["action"][0]
                s=self.move(s,code)

    def test_practice_match(self):
        from radio_arcade.practice import PracticeService
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{"RADIO_ARCADE_HOME":directory}):
            service=PracticeService("N0AAA")
            try:
                sid=service.create_game("poker")
                service.legal_action(sid,bytes([32]))
                for _ in range(150):
                    row=service.session(sid)
                    if row["status"]=="finished":break
                    s=self.game.decode_state(row["state"])
                    self.assertEqual(row["current_player"],"N0AAA")
                    code=0 if s["phase"]=="draw" else t.choices(s)[0]["action"][0]
                    service.legal_action(sid,bytes([code]))
                self.assertEqual(service.session(sid)["status"],"finished")
            finally:service.close()

    def test_invalid_actions_and_legacy_snapshot(self):
        s=self.game.new_state(self.players)
        self.assertEqual(len(self.game.encode_state(s)),55)
        s=self.move(s,0)
        with self.assertRaises(ValueError):self.move(s,32)
        s=self.start()
        for code in (0,t.FOLD,t.NEXT):
            with self.assertRaises(ValueError):self.move(s,code)
        b=bytearray(self.game.encode_state(s));b[14]+=1
        with self.assertRaises(ValueError):self.game.decode_state(b)
