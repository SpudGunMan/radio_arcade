"""Two real SDK plugin instances, simulated radio and host-owned Hand windows."""
import tempfile
import unittest
from radio_arcade.ragtime_integration import RagtimeArcade
from radio_arcade.discovery import Hand, Availability, encode_hand, ragtime_hand_value, decode_ragtime_hand
from radio_arcade.wire import Kind, decode
from ragtime_plugin import FakeRagtime, Plugin, pair, pump, advance

class HandsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = FakeRagtime(call="AG7SU", app=1, hands=True)
        self.b = FakeRagtime(call="K7ABC", app=1, hands=True)
        self.pa = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        self.pb = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        self.aa = RagtimeArcade(self.pa, data_dir=self.tmp.name+"/a", enable_web=False)
        self.ab = RagtimeArcade(self.pb, data_dir=self.tmp.name+"/b", enable_web=False)
        self.a.attach(self.pa); self.b.attach(self.pb)
        pair(self.a,self.b); pump(self.a,self.b)
        self.addCleanup(self.stop)
    def stop(self):
        self.pa.stop(); self.pb.stop(); pump(self.a,self.b)
    def choose(self, fake, game):
        fake.control("arcade","actions","find")
        pump(self.a,self.b)
        fake.control("arcade","match-scope",game)
        pump(self.a,self.b)
    def test_matching_and_confirmed_invitation(self):
        self.choose(self.a,"tic-tac-toe")
        self.choose(self.b,"tic-tac-toe")
        self.ab.engine.set_match_preferences(["tic-tac-toe"]); self.b.control("arcade","match-availability"); pump(self.a,self.b)
        self.assertEqual(len(self.b.sent),0)
        self.a.control("arcade","call-cq"); pump(self.a,self.b)
        self.assertEqual(len(self.a.sent),1)
        self.assertEqual(decode(self.a.sent[0].data).kind,Kind.ROLL_CALL)
        self.assertIsNotNone(self.a.sent[0].hands)
        self.assertEqual(len(self.ab.engine.cq_requests()),1)
        advance(17,self.a,self.b)
        players=self.aa.engine.nearby_players("tic-tac-toe")
        self.assertEqual([r["callsign"] for r in players],["K7ABC"])
        self.assertTrue(players[0]["available"] and players[0]["interested"])
        self.assertEqual(len(self.b.raised),1)
        self.assertEqual(len(self.b.sent),0)
        self.assertIn("K7ABC|1",{self.aa.tabs._cq_id(r) for r in self.aa.tabs._heard_cqs()})
        self.a.control("arcade","heard-cqs","K7ABC|1","open"); pump(self.a,self.b)
        self.assertEqual(len(self.a.sent),1)
        self.a.answer_ask({"game":"tic-tac-toe"}); pump(self.a,self.b)
        self.assertTrue(any(r["status"]=="invited" for r in self.ab.engine.sessions()))
    def test_default_silent_and_incompatible(self):
        self.choose(self.a,"tic-tac-toe")
        self.choose(self.b,"nim")
        self.a.control("arcade","call-cq"); pump(self.a,self.b)
        advance(17,self.a,self.b)
        self.assertFalse(self.b.raised)
        self.ab.engine.set_match_preferences(["nim"])
        self.b.control("arcade","match-availability"); pump(self.a,self.b)
        self.a.control("arcade","call-cq"); pump(self.a,self.b)
        advance(17,self.a,self.b)
        self.assertFalse(self.b.raised)
        self.assertFalse(self.aa.engine.nearby_players())
    def test_wait_for_host_and_accept_late_hand(self):
        self.a.hands_here=False
        self.choose(self.a,"tic-tac-toe")
        self.ab.engine.set_match_preferences(["tic-tac-toe"])
        self.ab.engine.set_match_availability(True)
        self.a.control("arcade","call-cq"); pump(self.a,self.b)
        self.assertIn("waiting", self.aa.tabs.cq_feedback.lower())
        self.assertIsNotNone(self.aa.transport._pending_cq)
        self.a.hands_here=True
        advance(6,self.a,self.b)
        advance(17,self.a,self.b)
        self.assertEqual([r["callsign"] for r in self.aa.engine.nearby_players()],["K7ABC"])
        self.assertIsNone(self.aa.transport._pending_cq)

    def test_preferences_not_changed_by_search(self):
        self.ab.engine.set_match_preferences(["nim"])
        self.ab.engine.set_match_availability(True)
        self.choose(self.b,"tic-tac-toe")
        self.assertEqual(self.ab.engine.discovery_games,["nim"])
        self.assertTrue(self.ab.engine.discovery_auto_reply)
        self.ab.engine.set_match_availability(False)
        self.assertEqual(self.ab.engine.discovery_games,["nim"])

    def test_app_codec(self):
        word=Hand("AG7SU",Availability.LOOKING,0xFFFF,-12,1)
        value=ragtime_hand_value(encode_hand(word))
        self.assertLessEqual(value,0xffffffff)
        self.assertEqual(decode_ragtime_hand(value,"AG7SU"),word)
        with self.assertRaises(ValueError): decode_ragtime_hand(0,"AG7SU")
