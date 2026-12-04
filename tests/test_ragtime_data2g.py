import unittest
from radio_arcade.ragtime_data2g import ArcadeFraming
from radio_arcade.ragtime_framing import wrap, decode_frame
from radio_arcade.wire import Packet, Kind, encode

class ArcadeFramingTests(unittest.TestCase):
    def setUp(self):
        self.tx = ArcadeFraming("AG7SU")
        self.rx = ArcadeFraming("K7ABC")
    def test_invite(self):
        raw = encode(Packet(1,Kind.INVITE,123,0,0,"AG7SU","K7ABC"))
        frames = self.tx.tx(raw)
        self.assertEqual(len(frames),1)
        record = decode_frame(frames[0])[0]
        self.assertTrue(record.start)
        self.assertEqual(record.to,"K7ABC")
        self.assertEqual(self.rx.rx(frames[0]),[raw])
        self.assertEqual(self.rx.rx(raw),[raw])
    def test_wrong_app_and_sender(self):
        raw = encode(Packet(1,Kind.INVITE,123,0,0,"AG7SU","K7ABC"))
        self.assertEqual(self.rx.rx(wrap(raw,app=2,sender="AG7SU")),[])
        self.assertEqual(self.rx.rx(wrap(raw,app=1,sender="W1AW")),[])
    def test_large_fragment(self):
        raw = encode(Packet(1,Kind.INVITE,123,0,0,"AG7SU","K7ABC",b"x"*210))
        frames = self.tx.tx(raw)
        self.assertGreater(len(frames),1)
        self.assertTrue(all(len(f)<=255 for f in frames))
        recovered = []
        for f in reversed(frames):
            recovered.extend(self.rx.rx(f))
        self.assertEqual(recovered,[raw])
    def test_native_marker_collision(self):
        raw = encode(Packet(160,Kind.INVITE,123,0,0,"AG7SU","K7ABC"))
        self.assertEqual(self.rx.rx(raw),[raw])
