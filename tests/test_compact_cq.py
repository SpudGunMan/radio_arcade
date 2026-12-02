"""Three-byte Ragtime CQ protocol and mixed-version compatibility tests.

All traffic is through FakeRagtime; no actual Data2G or PTT use.
"""
from __future__ import annotations

import tempfile
import unittest

from radio_arcade.compact_cq import CQ_MAGIC, encode_compact_cq, decode_compact_cq
from radio_arcade.wire import Packet, Kind, decode, encode

try:
    from ragtime_plugin import Plugin, FakeRagtime, Message, pair, pump, advance
    from radio_arcade.ragtime_integration import RagtimeArcade
except ImportError:
    Plugin = None


class CompactCodec(unittest.TestCase):
    def test_exact_three_byte_format_and_invalid_values(self):
        self.assertEqual(encode_compact_cq(1), b"\xfc\x01\x01")
        self.assertEqual(encode_compact_cq(255), b"\xfc\x01\xff")
        self.assertEqual(len(encode_compact_cq(255)), 3)
        for game in (0, 256, -1, True, 1.2, "1", None):
            with self.assertRaises(ValueError):
                encode_compact_cq(game)
        for frame in (b"", b"\xfc", b"\xfc\x01", b"\xfc\x01\x00",
                      b"\xfc\x02\x01", b"\xfc\x01\x01\x00",
                      b"\xff\x06\x14", bytearray(b"\xfc\x01\x01")):
            with self.assertRaises(ValueError, msg=repr(frame)):
                decode_compact_cq(frame)
        self.assertEqual(decode_compact_cq(encode_compact_cq(3)), 3)

    def test_airtime_estimate_from_actual_2026_12_01_host_mode(self):
        # Captured Ragtime+D2G at 19:20 PST:
        # existing App 20B + old 26B CQ + Hello 40B + frame marker 1B = 87B.
        # fsk8w50-r1/3 from MODE reply: 38B/codeword, 6.42s one to
        # 108.82s nine. D2G sends an extra control codeword.
        def duration(frame_size):
            framed = frame_size + 2 + frame_size // 254
            n = 1 + (1 + framed + 38 - 1) // 38
            return 6.42 + (108.82-6.42)*(n-1)/8
        old_bytes = 87
        new_with_hello = old_bytes - 26 + 3
        new_without_hello = new_with_hello - 40
        self.assertEqual((old_bytes,new_with_hello,new_without_hello),(87,64,24))
        self.assertAlmostEqual(duration(old_bytes),44.82)
        self.assertAlmostEqual(duration(new_with_hello),32.02)
        self.assertAlmostEqual(duration(new_without_hello),19.22)


@unittest.skipUnless(Plugin is not None, "Ragtime FakeRagtime unavailable")
class CompactCqIntegration(unittest.TestCase):
    def setUp(self):
        self.a_dir = tempfile.TemporaryDirectory()
        self.b_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.a_dir.cleanup)
        self.addCleanup(self.b_dir.cleanup)
        self.a = FakeRagtime(call="AG7SU",app=1,hands=True,hands_here=True)
        self.b = FakeRagtime(call="K7ABC",app=1,hands=True,hands_here=True)
        self.pa = Plugin(app=1,name="Radio Arcade",version="0.3.0",max_data=240)
        self.pb = Plugin(app=1,name="Radio Arcade",version="0.3.0",max_data=240)
        self.ra = RagtimeArcade(self.pa,data_dir=self.a_dir.name,enable_web=False)
        self.rb = RagtimeArcade(self.pb,data_dir=self.b_dir.name,enable_web=False)
        self.a.attach(self.pa)
        self.b.attach(self.pb)
        pair(self.a,self.b)
        pump(self.a,self.b)
        self.addCleanup(self.stop)

    def stop(self):
        self.pa.stop();self.pb.stop()
        pump(self.a,self.b)

    def test_default_cq_fits_three_bytes_and_hand_can_be_raised(self):
        self.rb.engine.set_match_preferences(["tic-tac-toe"])
        self.rb.engine.set_match_availability(True)
        self.ra.engine.call_cq("tic-tac-toe")
        pump(self.a,self.b)
        self.assertEqual(len(self.a.sent),1)
        self.assertEqual(self.a.sent[0].data,encode_compact_cq(1))
        self.assertEqual(self.b.sent,[])
        self.assertEqual(self.rb.engine.cq_requests()[0]["callsign"],"AG7SU")
        self.assertEqual(self.rb.engine.cq_requests()[0]["game_id"],1)
        # The receiver used Ragtime's outer Hands round, instead of a
        # copied legacy packet sequence, and queued a 63-bit Hand response.
        self.assertIsNotNone(self.b._hand)
        self.assertEqual(self.b._hand["from"],"AG7SU")
        advance(4,self.a,self.b)
        self.assertTrue(any(p["callsign"] == "K7ABC" for p in self.ra.engine.nearby_players()))

    def test_any_game_is_three_bytes_and_legacy_is_on_demand(self):
        self.ra.engine.call_cq()
        pump(self.a,self.b)
        self.assertEqual(self.a.sent[-1].data,encode_compact_cq(255))
        self.assertEqual(self.rb.engine.cq_requests()[0]["game_id"],255)
        # End the first Hand window before requesting the next one.
        advance(15,self.a,self.b)
        self.a.control("arcade","actions","find")
        pump(self.a,self.b)
        self.a.control("arcade","legacy-cq")
        pump(self.a,self.b)
        legacy = self.a.sent[-1].data
        decoded = decode(legacy)
        self.assertIsInstance(decoded,Packet)
        self.assertEqual(decoded.kind,Kind.ROLL_CALL)
        self.assertEqual(decoded.game,255)
        self.assertEqual(decoded.source,"AG7SU")
        self.assertEqual(len(legacy),26)
        self.assertFalse(legacy.startswith(CQ_MAGIC))
        self.assertTrue(any(c.get("id") == "legacy-cq"
                            for c in self.a.tabs["arcade"]["side"] if isinstance(c,dict)))

    def test_legacy_receiver_works_with_new_transport(self):
        original = encode(Packet(1,Kind.ROLL_CALL,0,1234,0,
                                 "K7ABC","*",b"\x01\x1e\x28"))
        # The compatibility path accepts v6 packets unchanged.
        msg = Message({"path":"broadcast","from":"K7ABC","data":__import__("base64").b64encode(original).decode(),
                       "hands":{"round":99,"delay_s":3.0,"channels":40,"can_raise":False}})
        self.ra.transport.received(msg)
        self.assertEqual(self.ra.engine.cq_requests()[-1]["callsign"],"K7ABC")

    def test_invalid_or_missing_metadata_never_creates_cq(self):
        import base64
        good = encode_compact_cq(1)
        samples = [
            (good,{}, "broadcast", None, False),
            (good,{"round":0,"delay_s":3.0,"channels":40}, "broadcast", None, False),
            (good,{"round":1,"delay_s":3.0,"channels":40}, "session", None, False),
            (good,{"round":1,"delay_s":3.0,"channels":40}, "broadcast","K7ABC",False),
            (good,{"round":1,"delay_s":3.0,"channels":40}, "broadcast",None,True),
            (good,{"round":1,"delay_s":1.01,"channels":40}, "broadcast",None,False),
            (good,{"round":1,"delay_s":3.0,"channels":5}, "broadcast",None,False),
            (b"\xfc\x02\x01",{"round":1,"delay_s":3.0,"channels":40},"broadcast",None,False),
            (b"\xfc\x01",{"round":1,"delay_s":3.0,"channels":40},"broadcast",None,False),
        ]
        before = len(self.ra.engine.cq_requests())
        for data,hands,path,to,sealed in samples:
            payload = {"path":path,"from":"K7ABC","data":base64.b64encode(data).decode(),"sealed":sealed}
            if hands: payload["hands"] = hands
            if to: payload["to"] = to
            self.ra.transport.received(Message(payload))
        self.assertEqual(len(self.ra.engine.cq_requests()),before)
        self.assertEqual(self.a.sent,[])

    def test_compact_from_any_game_uses_ragtime_round_for_dedupe(self):
        import base64
        data=base64.b64encode(encode_compact_cq(255)).decode()
        for round_num in (30,30,31):
            self.ra.transport.received(Message({
                "path":"broadcast","from":"K7ABC","data":data,
                "hands":{"round":round_num,"delay_s":3.0,"channels":40,"can_raise":False}
            }))
        self.assertEqual(len(self.ra.engine._roll_seen),2)
        self.assertEqual(self.ra.engine.cq_requests()[0]["game_id"],255)


if __name__ == "__main__":
    unittest.main()
