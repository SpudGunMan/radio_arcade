"""Data2G endpoint setup shared by desktop, TUI, and headless callers."""

from __future__ import annotations

import socket
import threading
import re
from queue import Queue, Empty
import time

from .connected import ConnectedConnection
from .kiss import KissConnection
from .service import ArcadeService, station_name
from .settings import Settings
from .ragtime_data2g import ArcadeFraming
from .ragtime_framing import decode_frame, wrap
from .ragtime_hands import app_tag, app_channel, pack_app_hand, unpack_app_hand
from .compact_cq import encode_compact_cq
from .discovery import decode_request, response_channel
from .wire import decode, Packet, Kind


def group_name(value: str) -> str:
    group = value.strip().upper()
    if not 1 <= len(group) <= 10 or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/- " for c in group):
        raise ValueError("broadcast group must be 1–10 letters, digits, spaces, / or -")
    if len(group.split()) >= 3 and group.split()[-2] == "FROM":
        raise ValueError("broadcast group cannot end with FROM followed by a callsign")
    return group


class BroadcastConnection(KissConnection):
    """Own the command connection that keeps the Data2G group open."""

    def __init__(self, host: str, kiss_port: int, command_port: int, group: str,
                 modem_mode: str = "", *, callsign: str = "",
                 station_id_mode: str = "application", cw_wpm: int = 20,
                 broadcast_framing: str = "native"):
        group = group_name(group)
        if broadcast_framing not in ("native", "ragtime"):
            raise ValueError("broadcast framing must be 'native' or 'ragtime'")
        if broadcast_framing == "ragtime" and not callsign:
            raise ValueError("Ragtime broadcast TX requires a callsign")
        self.broadcast_framing = broadcast_framing
        self.supports_compact = broadcast_framing == "native"
        self._compat = ArcadeFraming(callsign) if callsign else None
        self.host_managed_hands = broadcast_framing == "ragtime"
        self._active_hand_style = "native"
        self._incoming_app_windows = {}
        self._incoming_native_windows = {}
        self._known_calls = {callsign} if callsign else set()
        if station_id_mode not in ("auto", "application") or type(cw_wpm) is not int or not 15 <= cw_wpm <= 40:
            raise ValueError("station ID must be auto/application and CW speed 15–40 WPM")
        if station_id_mode == "auto" and not callsign:
            raise ValueError("a callsign is required for Data2G CWID")
        self.cwid_active = False
        self.cwid_warning: str | None = None
        self.supports_hands = False
        self.hand_channels = 40
        self._hand_handler = lambda _event, _payload: None
        self._active_hand_round = None
        self._ack_tag = 0
        self._command_send_lock = threading.Lock()
        self._command_reply = Queue()
        self._command_pending = None
        self._command = socket.create_connection((host, command_port), timeout=5)
        self._command_buffer = bytearray()
        try:
            self._command.settimeout(5)
            if station_id_mode == "auto":
                try:
                    self._command_exchange(f"MYCALL {station_name(callsign)}")
                    self._command_exchange("DATA2G ON")
                    self._command_exchange(f"CWID ONLY {cw_wpm}")
                except RuntimeError as exc:
                    self.cwid_warning = f"Data2G CWID unavailable ({exc}); using Radio Arcade IDs"
                else:
                    self.cwid_active = True
            try:
                version = self._command_exchange("VERSION",prefix="VERSION Data2G ")
                parts = version.rsplit(" ",1)[-1].split(".")
                self.supports_hands = tuple(int(p) for p in parts[:3]) >= (0,5,0)
                if self.supports_hands:
                    self._command_exchange("DATA2G ON")
                    if modem_mode.strip().lower().startswith(("n4-","n10-","fsk16r25-","fsk8r50-")):
                        self._command_exchange("BW500")
                        self.hand_channels = 8
            except (RuntimeError,ValueError):
                self.supports_hands = False
            line = self._command_exchange(f"BCAST OPEN {group}", prefix="BCAST PORT ")
            group_port = int(line.rsplit(" ", 1)[1])
            ragtime_port = group_port if group == "D2G" else None
            if group != "D2G" and callsign:
                try:
                    line = self._command_exchange(
                        f"BCAST OPEN D2G FROM {station_name(callsign)}",
                        prefix="BCAST PORT ")
                    ragtime_port = int(line.rsplit(" ", 1)[1])
                    if ragtime_port == group_port:
                        raise RuntimeError("Data2G returned the legacy port for D2G")
                except (RuntimeError, ValueError):
                    if broadcast_framing == "ragtime":
                        raise
                    # A legacy-only host may not support multiple BCAST groups.
                    ragtime_port = None
            if broadcast_framing == "ragtime" and ragtime_port is None:
                raise RuntimeError("Ragtime D2G broadcast group is unavailable")
            self.ragtime_port = ragtime_port
            self.modem_mode = modem_mode.strip().lower()
            self.receive_ports = {group_port} | ({ragtime_port} if ragtime_port is not None else set())
            self._legacy_port = group_port
            self._tx_port = ragtime_port if broadcast_framing == "ragtime" else group_port
            if modem_mode:
                modem_mode = modem_mode.strip().lower()
                if not re.fullmatch(r"[a-z0-9][a-z0-9/-]{0,63}", modem_mode):
                    raise ValueError("broadcast modem mode must be a Data2G mode name")
                self._command_exchange(f"BCAST MODE {self._tx_port} {modem_mode}")
            # Query once during the serialized startup handshake, before the
            # asynchronous command reader owns the socket. MODES ends in OK.
            self.gear_modes = {}
            self.gear_modes_error = ''
            try:
                self.gear_modes = self._discover_gear_modes()
            except ValueError as exc:
                self.gear_modes_error = str(exc)
            self._command.settimeout(None)
            super().__init__(host, kiss_port, group_port)
            if self.supports_hands:
                self.enable_refs()
            self._command_thread = threading.Thread(target=self._drain_commands, daemon=True)
            self._command_thread.start()
        except Exception:
            self._command.close()
            raise

    def _convert_received(self, port: int, payload: bytes) -> list[bytes]:
        current_ref = getattr(self, "current_ref", None)
        ref = current_ref.get("id") if isinstance(current_ref, dict) else None
        if port == self.ragtime_port:
            if self._compat is None:
                return []
            try:
                records = decode_frame(payload, app=1)
            except ValueError:
                return []
            for record in records:
                self._known_calls.add(record.sender)
                if len(self._known_calls) > 512:
                    # Hash-only Hand resolution uses a bounded recent-call set.
                    self._known_calls = {self._compat.callsign, record.sender}
                if record.hands and ref is not None and not record.to and not record.sealed:
                    round_id, delay, channels = record.hands
                    if channels in (8,20,40) and 30 <= delay <= 200:
                        self._incoming_app_windows[ref] = (
                            record.sender, round_id, delay / 10.0, channels)
                        if len(self._incoming_app_windows) > 128:
                            self._incoming_app_windows.pop(next(iter(self._incoming_app_windows)))
            return self._compat.rx(payload, allow_native=False)
        # Legacy-group reception is unchanged; keep native Hand contexts for
        # interoperability even if we're transmitting on Ragtime's D2G.
        frames = self._compat.rx(payload, allow_native=True) if self._compat else [payload]
        if ref is not None and frames:
            try:
                packet = decode(frames[0])
                if isinstance(packet, Packet) and packet.kind == Kind.ROLL_CALL:
                    delay, channels = decode_request(packet.payload)
                    self._incoming_native_windows[ref] = (packet.sequence, channels)
                    if len(self._incoming_native_windows) > 128:
                        self._incoming_native_windows.pop(next(iter(self._incoming_native_windows)))
            except (ValueError, IndexError):
                pass
        return frames

    def retry_min_delay(self) -> float:
        """Pace retries to at least the estimated round-trip burst time of the active mode."""
        info = self.gear_modes.get(self.modem_mode) if hasattr(self, "gear_modes") else None
        if not info or not info.get("bps"):
            return 0.0
        tx_s = (40 * 8) / float(info["bps"])
        return max(3.0, min(60.0, tx_s * 2.5 + 3.0))

    def send(self, payload: bytes) -> None:
        if self.broadcast_framing == "ragtime":
            frames = self._compat.tx(payload)
            # Queue all fragments in order; each KISS frame remains within 255.
            for frame in frames:
                self.send_port(frame, self._tx_port)
        else:
            self.send_port(payload, self._tx_port)

    def send_ackmode(self, payload: bytes, tag: int) -> None:
        if self.broadcast_framing == "ragtime":
            raise RuntimeError("Use App 1 send_roll_call for a Ragtime Hands window")
        self.send_ackmode_port(payload, tag, self._tx_port)

    def _discover_gear_modes(self):
        from .gearbox import parse_host_modes
        self._command.sendall(b"MODES\r")
        lines = []
        for _ in range(2048):
            line = self._command_line()
            if line == "WRONG":
                raise ValueError("Data2G host does not support MODES")
            if line == "OK":
                return parse_host_modes(lines)
            if line.startswith(("MODE ", "CHANNELS ", "THRESHOLD ")):
                lines.append(line)
        raise RuntimeError("Data2G MODES response exceeded limit")

    def _command_line(self) -> str:
        """Read one CR/LF-delimited reply, preserving extra notifications."""
        while True:
            indexes = [pos for pos in (self._command_buffer.find(b"\r"),
                                       self._command_buffer.find(b"\n")) if pos >= 0]
            if indexes:
                n = min(indexes)
                line = bytes(self._command_buffer[:n]).decode("ascii", "replace").strip()
                del self._command_buffer[:n + 1]
                if line:
                    return line
                continue
            if len(self._command_buffer) >= 2048:
                raise RuntimeError("Data2G command response is too long")
            chunk = self._command.recv(256)
            if not chunk:
                raise RuntimeError("Data2G command socket closed")
            self._command_buffer.extend(chunk)

    def _command_exchange(self, line: str, prefix: str = "OK") -> str:
        self._command.sendall(line.encode("ascii") + b"\r")
        for _ in range(32):
            response = self._command_line()
            if response == prefix or (prefix != "OK" and response.startswith(prefix)):
                return response
            if response == "WRONG":
                raise RuntimeError(f"Data2G rejected {line!r}")
            # MYCALL can emit REGISTERED after OK. Ignore asynchronous notices.
        raise RuntimeError(f"No {prefix!r} reply for {line!r}")

    def set_hand_handler(self, callback):
        self._hand_handler = callback or (lambda _event, _payload: None)

    def _hand_status(self, line: str) -> None:
        pieces=line.split()
        if not pieces or pieces[0] != "HAND":return
        try:
            if len(pieces)>=5 and pieces[1].isdigit() and all(c in "0123456789abcdefABCDEF" for c in pieces[2]):
                channel = int(pieces[1])
                word = int(pieces[2], 16)
                payload={"round":self._active_hand_round,"channels":self.hand_channels,
                         "channel":channel,"payload":word,
                         "snr":float(pieces[3]),"dt":float(pieces[4])}
                if self._active_hand_style == "ragtime":
                    sender, value = unpack_app_hand(word, tuple(self._known_calls))
                    if not any(app_channel(sender, self._active_hand_round, width) == channel
                               for width in (8,20,40) if width <= self.hand_channels):
                        return
                    payload["sender"] = sender
                    payload["value"] = value
                self._hand_handler("heard",payload)
            elif len(pieces)>=2 and pieces[1] == "END":
                round_id=self._active_hand_round
                self._active_hand_round=None
                self._active_hand_style = "native"
                self._hand_handler("end",{"round":round_id})
            elif len(pieces)>=3 and pieces[1] in ("SENT","DROPPED"):
                self._hand_handler(pieces[1].lower(),{"channel":int(pieces[2])})
        except (ValueError,TypeError):
            return

    def _drain_commands(self):
        try:
            while not self.closed.is_set():
                line=self._command_line()
                if line in ("OK","WRONG"):
                    # The lock serializes issued commands, so each response
                    # belongs to the single in-flight command (if any).
                    pending=self._command_pending
                    if pending is not None:
                        self._command_pending = None
                        pending.put_nowait(line)
                elif line.startswith("HAND "):
                    self._hand_status(line)
        except (OSError,RuntimeError):
            pass
        finally:
            pending=self._command_pending
            if pending is not None:
                self._command_pending=None
                pending.put_nowait("CLOSED")
            if not self.closed.is_set():
                self.closed.set()
                self.on_status("offline", None)

    def _hand_command(self, line: str, *, timeout: float = 2.0) -> bool:
        if not self.supports_hands or self.closed.is_set():
            return False
        with self._command_send_lock:
            result=Queue(maxsize=1)
            self._command_pending = result
            try:
                self._command.sendall(line.encode("ascii")+b"\r")
                return result.get(timeout=timeout) == "OK"
            except (OSError,Empty):
                return False
            finally:
                self._command_pending = None

    def set_broadcast_mode(self, mode: str) -> str:
        """Change this connection's TX mode without disconnecting games.

        The receive thread owns command replies. Reuse its single-in-flight
        queue and lock; never race a read on the command socket. The Data2G
        mode change does not itself transmit RF or change the receive filter.
        """
        from .gearbox import valid_mode
        mode=valid_mode(mode)
        if self.closed.is_set():
            raise RuntimeError('Data2G connection is offline')
        with self._command_send_lock:
            reply=Queue(maxsize=1)
            self._command_pending=reply
            try:
                self._command.sendall(f'BCAST MODE {self._tx_port} {mode}\r'.encode('ascii'))
                result=reply.get(timeout=3.0)
            except Empty as exc:
                raise RuntimeError('Data2G did not acknowledge the mode change') from exc
            finally:
                self._command_pending=None
        if result!='OK':
            raise RuntimeError('Data2G refused mode '+mode)
        self.modem_mode=mode
        return mode

    def send_hand(self, ref: int, tag: int, delay_s: float, channel: int, payload: int) -> bool:
        context = self._incoming_app_windows.pop(ref, None)
        if context is not None:
            caller, round_id, delay_s, channels = context
            width = min(channels, self.hand_channels)
            try:
                word = pack_app_hand(self._compat.callsign, payload)
                channel = app_channel(self._compat.callsign, round_id, width)
                tag = app_tag(caller, round_id)
            except (ValueError, TypeError):
                return False
            return self._hand_command(
                f"HAND SEND {ref} {tag} {delay_s:.1f} {channel} {word:016x}", timeout=1.0)
        native = self._incoming_native_windows.pop(ref, None)
        if native is not None:
            round_id, channels = native
            try:
                channel = response_channel(self._compat.callsign, round_id,
                                           min(channels, self.hand_channels))
            except (ValueError, TypeError):
                return False
        elif self.broadcast_framing == "ragtime":
            return False  # no reference to an actually heard window
        if not 0 <= channel < self.hand_channels or not 0 <= payload < 1<<63:
            return False
        return self._hand_command(
            f"HAND SEND {ref} {tag} {delay_s:.1f} {channel} {payload:016x}", timeout=1.0)

    def send_roll_call(self, frame: bytes, tag: int, channels: int, *,
                       delay_s: float = 3.0, legacy: bool = False) -> None:
        if self.broadcast_framing == "ragtime":
            packet = decode(frame)
            if (not isinstance(packet, Packet) or packet.kind != Kind.ROLL_CALL
                    or packet.source != self._compat.callsign
                    or packet.destination != "*" or packet.session != 0
                    or packet.revision != 0 or packet.sequence == 0):
                raise ValueError("invalid App 1 CQ packet")
            delay, requested_channels = decode_request(packet.payload)
            if requested_channels != channels or abs(delay_s * 10 - delay) > 0.05:
                raise ValueError("App 1 CQ window disagrees with discovery request")
            if not self.supports_hands or self._active_hand_round is not None:
                raise RuntimeError("Data2G Hand listening is unavailable or already in use")
            if channels > self.hand_channels or channels not in (8, 20, 40):
                raise ValueError("App 1 Hands exceed the host's channel map")
            data = frame if legacy else encode_compact_cq(packet.game)
            wire = wrap(data, app=1, sender=self._compat.callsign,
                        hands=(packet.sequence, delay, channels))
            self._ack_tag = (self._ack_tag % 65535) + 1
            ack = self._ack_tag
            seed = app_tag(packet.source, packet.sequence)
            self._active_hand_round = packet.sequence
            self._active_hand_style = "ragtime"
            command = (f"HAND LISTEN {delay_s:.1f} {seed} {ack:04x} " +
                       " ".join(map(str, range(channels))))
            if not self._hand_command(command, timeout=2.0):
                self._active_hand_round = None
                self._active_hand_style = "native"
                raise RuntimeError("Data2G refused App 1 Hand listening window")
            try:
                self.send_ackmode_port(wire, ack, self._tx_port)
            except Exception:
                self._hand_command("HAND CANCEL")
                self._active_hand_round = None
                self._active_hand_style = "native"
                raise
            return
        packet = decode(frame)
        if not self.supports_hands or self._active_hand_round is not None:
            raise RuntimeError("Data2G Hand listening is unavailable or already in use")
        if channels > self.hand_channels or channels not in (8,20,40):
            raise ValueError("invalid Hand channel map")
        self._ack_tag = (self._ack_tag % 65535) + 1
        ack=self._ack_tag
        # HAND LISTEN must be armed *before* sending the KISS frame. The
        # ACKMODE tag ties it to the correct burst even when TX is queued.
        cmd=f"HAND LISTEN {delay_s:.1f} {tag} {ack:04x} " + " ".join(map(str,range(channels)))
        self._active_hand_round=packet.sequence
        if not self._hand_command(cmd,timeout=2.0):
            self._active_hand_round=None
            raise RuntimeError("Data2G would not open a Hand listening window")
        try:
            self.send_ackmode(frame,ack)
        except Exception:
            self._hand_command("HAND CANCEL")
            self._active_hand_round=None
            raise

    def close(self) -> None:
        super().close()
        try:
            self._command.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._command.close()
        if self._command_thread is not threading.current_thread():
            self._command_thread.join(timeout=2.0)


def create_service(settings: Settings) -> ArcadeService:
    call = station_name(settings.callsign)
    if settings.station_id_mode not in ("auto", "application") or type(settings.cw_wpm) is not int or not 15 <= settings.cw_wpm <= 40:
        raise ValueError("station ID must be auto/application and CW speed 15–40 WPM")
    if settings.observer_mode and settings.transport != "broadcast":
        raise ValueError("observer mode requires KISS broadcast transport")
    if settings.transport == "practice":
        from .practice import PracticeService
        engine=PracticeService(call, ai_difficulty=settings.ai_difficulty)
        engine.station_locator=lambda:settings.locator
        return engine
    # Do not enable autonomous modem transmissions for receive-only observers
    # or initially TX-disabled clients; explicit later TX uses the app fallback.
    modem_id_mode = (settings.station_id_mode if settings.tx_enabled and not settings.observer_mode
                     else "application")
    if settings.transport == "broadcast":
        transport = BroadcastConnection(settings.host, settings.kiss_port, settings.command_port,
                                        settings.group, settings.broadcast_mode, callsign=call,
                                        station_id_mode=modem_id_mode, cw_wpm=settings.cw_wpm,
                                        broadcast_framing=settings.broadcast_framing)
    elif settings.transport == "connected":
        transport = ConnectedConnection(settings.host, settings.command_port, call,
                                       station_id_mode=modem_id_mode, cw_wpm=settings.cw_wpm)
    else:
        raise ValueError(f"unsupported transport {settings.transport!r}")
    try:
        engine=ArcadeService(call, transport, observer_mode=settings.observer_mode,
                             tx_enabled=settings.tx_enabled,
                             discovery_auto_reply=settings.discovery_auto_reply,
                             discovery_status=settings.discovery_status,
                             discovery_games=settings.discovery_games,
                             discovery_legacy_cq=settings.discovery_legacy_cq)
        engine.station_locator=lambda:settings.locator
        return engine
    except Exception:
        transport.close()
        raise
