"""Prove legacy receive compatibility with no on-air or KISS writes."""
import socket
import threading
import time

from radio_arcade.kiss import encode as kiss_encode
from radio_arcade.live_legacy_listener import LegacyLiveListener
from radio_arcade.live_games import submission
from radio_arcade.live_dx import checkin_packet
from radio_arcade.settings import Settings
from radio_arcade.wire import encode as wire_encode


def test_default_framing_is_ragtime_but_saved_native_selection_is_respected(tmp_path):
    path=tmp_path/'settings.json'
    assert Settings.load(path).broadcast_framing=='ragtime'
    old=Settings(broadcast_framing='native')
    old.save(path)
    assert Settings.load(path).broadcast_framing=='native'


def test_ragames_receives_native_live_only_no_kiss_writes():
    cmd_server=socket.socket();cmd_server.bind(('127.0.0.1',0));cmd_server.listen()
    kiss_server=socket.socket();kiss_server.bind(('127.0.0.1',0));kiss_server.listen()
    packets=[];errors=[];sent_commands=[]
    done=threading.Event()
    def host():
        try:
            cmd,_=cmd_server.accept(); cmd.settimeout(2)
            with cmd:
                sent_commands.append(cmd.recv(1024))
                cmd.sendall(b'BCAST PORT 3\r\nOK\r\n')
                kiss,_=kiss_server.accept()
                with kiss:
                    kiss.settimeout(.35)
                    valid=wire_encode(checkin_packet('K7ABC','6ABC','CN85'))
                    kiss.sendall(kiss_encode(valid,4))  # another group, ignored
                    kiss.sendall(kiss_encode(valid,3))
                    kiss.sendall(kiss_encode(valid,3))
                    kiss.sendall(kiss_encode(wire_encode(submission('K7ABC','1ABC','A')),3))
                    try:
                        extra=kiss.recv(4096)
                        if extra: errors.append('KISS emitted data: '+repr(extra))
                    except socket.timeout:
                        pass
                    done.set()
        except Exception as exc:
            errors.append(repr(exc));done.set()
    thread=threading.Thread(target=host,daemon=True);thread.start()
    listener=LegacyLiveListener(lambda p,ref:packets.append((p,ref)),
             command_port=cmd_server.getsockname()[1],kiss_port=kiss_server.getsockname()[1],retry_seconds=100)
    try:
        assert done.wait(4),errors
        time.sleep(.1)
        assert not errors,errors
        assert sent_commands==[b'BCAST OPEN RAGAMES\r']
        assert len(packets)==3
        assert all(ref=={'group':'RAGAMES'} for _,ref in packets)
        assert packets[0][0]==wire_encode(checkin_packet('K7ABC','6ABC','CN85'))
    finally:
        listener.close();cmd_server.close();kiss_server.close();thread.join(3)


def test_bad_frame_is_not_forwarded():
    # _accept only decodes; it cannot transmit and doesn't mutate game state.
    listener=object.__new__(LegacyLiveListener)
    seen=[];listener.group='RAGAMES';listener.on_frame=lambda *a:seen.append(a)
    listener._accept(b'garbage')
    listener._accept(wire_encode(submission('K7ABC','1ABC','A')))
    assert len(seen)==1
