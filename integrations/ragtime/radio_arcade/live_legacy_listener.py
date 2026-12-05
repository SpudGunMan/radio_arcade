"""Optional, strictly receive-only listener for pre-Ragtime RAGAMES broadcasts.

Ragtime owns its D2G KISS endpoint and all transmissions. A separate local
Data2G command connection opens RAGAMES for reception only. We forward only
complete native Arcade Live submissions: no RF, sends, replies or other game
mutations are possible from this compatibility listener.
"""
from __future__ import annotations

import re
import socket
import threading

from .kiss import Decoder
from .live_rx_diagnostics import trace
from .wire import Kind, Packet, decode


class LegacyLiveListener:
    def __init__(self, on_frame, *, host='127.0.0.1', command_port=8300,
                 kiss_port=8100, group='RAGAMES', retry_seconds=8):
        self.on_frame = on_frame
        self.host = host
        self.command_port = command_port
        self.kiss_port = kiss_port
        self.group = group
        self.retry_seconds = retry_seconds
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self._run, name='arcade-legacy-rx', daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stopped.is_set():
            try:
                with socket.create_connection((self.host, self.command_port), timeout=3) as cmd:
                    cmd.settimeout(3)
                    cmd.sendall(('BCAST OPEN ' + self.group + '\r').encode('ascii'))
                    port = self._opened_port(cmd)
                    trace('legacy_group_opened', group=self.group, reason='port_' + str(port))
                    with socket.create_connection((self.host, self.kiss_port), timeout=3) as kiss:
                        kiss.settimeout(0.8)
                        decoder = Decoder()
                        while not self.stopped.is_set():
                            try:
                                chunk = kiss.recv(4096)
                            except socket.timeout:
                                continue
                            if not chunk:
                                raise ConnectionError('KISS disconnected')
                            for p, command, payload in decoder.feed_all(chunk):
                                if p == port and command == 0:
                                    self._accept(payload)
            except (OSError, ConnectionError, ValueError) as exc:
                if not self.stopped.is_set():
                    trace('legacy_group_unavailable', group=self.group, reason=type(exc).__name__)
            self.stopped.wait(self.retry_seconds)

    @staticmethod
    def _opened_port(cmd):
        pending = bytearray()
        for _ in range(64):
            b = cmd.recv(1024)
            if not b:
                raise ConnectionError('No group-port reply')
            pending.extend(b)
            if len(pending) > 16384:
                raise ValueError('Excessive group-port response')
            # Data2G answers BCAST OPEN with BCAST PORT N then OK.
            match = re.search(rb'BCAST PORT ([0-9]{1,2})(?:\r|\n)', pending)
            if match:
                port = int(match.group(1))
                if 1 <= port <= 15:
                    return port
                raise ValueError('Invalid KISS group port')
        raise ValueError('Group port not supplied')

    def _accept(self, payload):
        try:
            record = decode(payload)
        except (ValueError, KeyError, IndexError, UnicodeDecodeError):
            trace('legacy_frame_rejected', group=self.group, reason='malformed_native_packet')
            return
        if not isinstance(record, Packet) or record.kind != Kind.LIVE_SUBMISSION:
            return
        try:
            self.on_frame(payload, {'group': self.group})
        except Exception as exc:
            trace('legacy_ingress_error', group=self.group, reason=type(exc).__name__)

    def close(self):
        self.stopped.set()
        if self.thread is not threading.current_thread():
            self.thread.join(timeout=4)
