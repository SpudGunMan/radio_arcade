"""Mock-host tests for dual groups and App 1 TX/RX routing."""
import threading
import unittest
from unittest.mock import patch

from radio_arcade.kiss import KissConnection
from radio_arcade.transport_factory import BroadcastConnection
from radio_arcade.ragtime_framing import decode_frame, wrap
from radio_arcade.ragtime_hands import app_channel, app_tag, pack_app_hand, unpack_app_hand
from radio_arcade.compact_cq import encode_compact_cq
from radio_arcade.discovery import Hand, Availability, encode_hand, encode_request
from radio_arcade.wire import Packet, Kind, encode, decode

class CommandSocket:
    def __init__(self):
        self.pending = bytearray()
        self.commands = []
    def sendall(self, data):
        command = data.decode("ascii").strip()
        self.commands.append(command)
        if command == "VERSION":
            response = "VERSION Data2G 0.5.0\r"
        elif command.startswith("BCAST OPEN D2G"):
            response = "BCAST PORT 3\r"
        elif command.startswith("BCAST OPEN RAGAMES"):
            response = "BCAST PORT 2\r"
        else:
            response = "OK\r"
        self.pending.extend(response.encode("ascii"))
    def recv(self,n):
        result=bytes(self.pending[:n]);del self.pending[:n];return result
    def settimeout(self, x): pass
    def shutdown(self, x): pass
    def close(self): pass

class BroadcastCompatTests(unittest.TestCase):
    def link(self, mode):
        sent = []
        sock = CommandSocket()
        def fake_init(link, host, port, kiss_port, on_frame=None):
            link.kiss_port = kiss_port
            link.on_frame = on_frame
            link.on_frame_with_ref = None
            link.on_status = lambda *_: None
            link.closed = threading.Event()
        def send(link, frame, port):
            sent.append((port,bytes(frame)))
        with (patch("radio_arcade.transport_factory.socket.create_connection",return_value=sock),
              patch.object(KissConnection, "__init__",fake_init),
              patch.object(KissConnection,"send_port",send),
              patch.object(KissConnection,"enable_refs",lambda link: None),
              patch.object(KissConnection,"close",lambda link: link.closed.set()),
              patch.object(BroadcastConnection,"_drain_commands",lambda link: None)):
            link = BroadcastConnection("127.0.0.1",8100,8300,"RAGAMES",
                    callsign="AG7SU",station_id_mode="application",
                    broadcast_framing=mode)
        link.send_port = lambda frame, port: sent.append((port, bytes(frame)))
        link.close = lambda: link.closed.set()
        return link,sock,sent

    def test_ragtime_tx_and_dual_receive(self):
        link,sock,sent=self.link("ragtime")
        self.assertEqual(link.receive_ports,{2,3})
        self.assertEqual(link.ragtime_port,3)
        self.assertTrue(link.supports_hands)
        self.assertFalse(link.supports_compact)
        invite = encode(Packet(1,Kind.INVITE,567,0,0,"AG7SU","K7ABC"))
        link.send(invite)
        self.assertEqual(len(sent),1)
        self.assertEqual(sent[0][0],3)
        record=decode_frame(sent[0][1])[0]
        self.assertEqual((record.app,record.sender,record.to),(1,"AG7SU","K7ABC"))
        self.assertEqual(link._convert_received(3,sent[0][1]),[invite])
        self.assertEqual(link._convert_received(2,invite),[invite])
        self.assertEqual(link._convert_received(3,invite),[])
        self.assertIn("BCAST OPEN D2G FROM AG7SU",sock.commands)
        with self.assertRaises(RuntimeError):
            link.send_ackmode(invite,123)
        link.close()

    def test_app_cq_tx_uses_ragtime_hands_tag_and_ackmode(self):
        link,sock,sent=self.link("ragtime")
        commands=[]
        acks=[]
        link._hand_command = lambda line, **kwargs: commands.append(line) or True
        link.send_ackmode_port = lambda frame, tag, port: acks.append((frame,tag,port))
        raw=encode(Packet(1,Kind.ROLL_CALL,0,42,0,"AG7SU","*",
                          encode_request(30,8)))
        link.send_roll_call(raw, 99, 8, delay_s=3.0)
        self.assertEqual(len(commands),1)
        self.assertIn(f"HAND LISTEN 3.0 {app_tag('AG7SU',42)}",commands[0])
        self.assertEqual(len(acks),1)
        frame, tag, port = acks[0]
        self.assertEqual(port,3)
        record = decode_frame(frame)[0]
        self.assertEqual(record.hands,(42,30,8))
        self.assertEqual(record.data,encode_compact_cq(1))
        self.assertEqual(link._active_hand_style,"ragtime")
        self.assertEqual(link._active_hand_round,42)
        link.close()

    def test_app_cq_rx_reconstructed_and_answered_with_app_hand(self):
        link,sock,sent=self.link("ragtime")
        link.current_ref={"id":77,"snr":-12}
        wire=wrap(encode_compact_cq(1),app=1,sender="K7ABC",
                  hands=(99,30,8),timestamp=5)
        frames=link._convert_received(3,wire)
        self.assertEqual(len(frames),1)
        packet=decode(frames[0])
        self.assertEqual((packet.source,packet.kind,packet.sequence),
                         ("K7ABC",Kind.ROLL_CALL,99))
        commands=[]
        link._hand_command=lambda command, **kwargs: commands.append(command) or True
        raw = encode_hand(Hand("AG7SU",Availability.LOOKING,1,None,1))
        self.assertTrue(link.send_hand(77,0,3.0,0,raw))
        expected=(f"HAND SEND 77 {app_tag('K7ABC',99)} 3.0 "
                  f"{app_channel('AG7SU',99,8)} {pack_app_hand('AG7SU',raw):016x}")
        self.assertEqual(commands,[expected])
        self.assertEqual(link._incoming_app_windows,{})
        link.close()

    def test_heard_app_hand_reports_sender_and_value(self):
        link,sock,sent=self.link("ragtime")
        link._active_hand_round=42
        link._active_hand_style="ragtime"
        link._known_calls.add("K7ABC")
        link.hand_channels=8
        events=[]
        link.set_hand_handler(lambda kind, value: events.append((kind,value)))
        raw = encode_hand(Hand("K7ABC",Availability.LOOKING,1,None,1))
        word = pack_app_hand("K7ABC",raw)
        call, value = unpack_app_hand(word)
        self.assertEqual(call,"K7ABC")
        channel=app_channel("K7ABC",42,8)
        link._hand_status(f"HAND {channel} {word:016x} -14 0.1")
        self.assertEqual(events[0][0],"heard")
        self.assertEqual((events[0][1]["sender"],events[0][1]["value"]),
                         ("K7ABC",value))
        link._hand_status("HAND END")
        self.assertEqual(events[-1][0],"end")
        link.close()

    def test_native_tx_remains_native_and_rx_accepts_ragtime(self):
        link,sock,sent=self.link("native")
        invite = encode(Packet(1,Kind.INVITE,567,0,0,"AG7SU","K7ABC"))
        link.send(invite)
        self.assertEqual(sent,[(2,invite)])
        peer,sock2,wire=self.link("ragtime")
        peer.send(invite)
        self.assertEqual(link._convert_received(3,wire[0][1]),[invite])
        link.close();peer.close()
