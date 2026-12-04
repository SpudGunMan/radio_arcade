import unittest
from radio_arcade.ragtime_framing import (AppRecord, encode_frame, decode_frame, wrap, pack_call, payload_room)

class FramingTests(unittest.TestCase):
    def test_published_callsign(self):
        self.assertEqual(pack_call("AG7EW").hex(),"077a22d8")
    def test_golden(self):
        frame = bytes.fromhex("a0500f077a22d800000001020304000100ff")
        r = AppRecord(1,"AG7EW",b"\xff",0,0x01020304)
        self.assertEqual(encode_frame(r), frame)
        self.assertEqual(decode_frame(frame), [r])
    def test_multi_and_optional(self):
        a = AppRecord(1,"AG7SU",b"abc",3,42,"K7ABC","hi",True,False,(4,50,8))
        b = AppRecord(2,"N0CALL",b"xyz",0,42)
        self.assertEqual(decode_frame(encode_frame(a,b),app=2),[b])
        self.assertEqual(decode_frame(encode_frame(a,b)),[a,b])
    def test_lengths(self):
        for sender in ("A","ABC","AG7SU","AB1CDE/XYZ"):
            for to in (None,"W1ABC"):
                room = payload_room(app=1,sender=sender,to=to)
                frame = wrap(b"x"*room,app=1,sender=sender,to=to,timestamp=0)
                self.assertEqual(len(frame),255)
                self.assertEqual(decode_frame(frame)[0].data,b"x"*room)
                with self.assertRaises(ValueError):
                    wrap(b"x"*(room+1),app=1,sender=sender,to=to,timestamp=0)
    def test_bad_outer(self):
        good = wrap(b"ok",app=1,sender="AG7SU",timestamp=1)
        for bad in (b"",b"native",b"\xa1",good[:-1],good+b"\x50\x80\x80",good+b"\x00"):
            with self.assertRaises(ValueError):
                decode_frame(bad)
    def test_skip_records(self):
        good = wrap(b"ok",app=1,sender="AG7SU",timestamp=1)
        self.assertEqual(decode_frame(b"\xa0\x01\x01x\x50\x01x"+good[1:]),decode_frame(good))
    def test_invalid_calls(self):
        for call in ("","ABC DEF","abcdefgh","A"*11,"A!"):
            with self.assertRaises(ValueError):
                pack_call(call)
    def test_notice_and_hands_limits(self):
        with self.assertRaises(ValueError):
            wrap(b"",app=1,sender="AG7SU",notice="é"*25)
        with self.assertRaises(ValueError):
            wrap(b"",app=1,sender="AG7SU",hands=(0,50,8))
