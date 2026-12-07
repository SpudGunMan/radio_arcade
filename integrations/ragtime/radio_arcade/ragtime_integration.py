"""Ragtime App 1 transport for the Radio Arcade engine.

Ragtime owns the Data2G host, sessions, regulatory controls and airtime.  This
module only carries opaque Radio Arcade frames through Ragtime's plugin API.
No independent modem, rig, KISS socket or PTT access is opened.
"""
from __future__ import annotations

from collections import deque
from hashlib import blake2s
import math
import json
import os
import sys
from pathlib import Path
import struct
import threading
import time
import webbrowser

from .service import ArcadeService, station_name
from .settings import Settings
from .store import SessionStore
from .wire import Kind, Packet, decode, encode
from .discovery import decode_request, encode_request, ragtime_hand_value
from .compact_cq import CQ_MAGIC, encode_compact_cq, decode_compact_cq
from .ragtime_short import MAGIC as SHORT_GAME_MAGIC, compact_game_packet, expand_game_packet

APP_ID = 1
# Invalid as a v6 compact frame: its second byte is always <= 15.
FRAGMENT_MAGIC = b"\x00\xf1\x01"
_FRAGMENT = struct.Struct("!3s8sBBH")
MAX_FRAME = 240
MAX_PENDING = 64
ASSEMBLY_TTL = 600.0


def fragment(frame: bytes, room: int) -> list[bytes]:
    """Use original Radio Arcade bytes when possible, otherwise fragment.

    Fragments do not have a meaning outside App 1. Each piece has a digest,
    index, count and total size, so incomplete or corrupt assemblies cannot
    enter the game engine.
    """
    if not 1 <= len(frame) <= MAX_FRAME:
        raise ValueError("Radio Arcade frame must contain 1..240 bytes")
    if room >= len(frame):
        return [frame]
    capacity = room - _FRAGMENT.size
    if capacity < 1:
        raise ValueError("Ragtime App message room is too small")
    count = math.ceil(len(frame) / capacity)
    if count > 255:
        raise ValueError("too many Ragtime fragments")
    digest = blake2s(frame, digest_size=8).digest()
    return [
        _FRAGMENT.pack(FRAGMENT_MAGIC, digest, i, count, len(frame)) +
        frame[i * capacity:(i + 1) * capacity]
        for i in range(count)
    ]


class Reassembler:
    """Bounded, sender-scoped partial frames with a monotonic expiration."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.pending = {}

    def receive(self, sender: str, data: bytes, path: str = "broadcast") -> bytes | None:
        now = self.clock()
        for key, row in list(self.pending.items()):
            if now - row["time"] > ASSEMBLY_TTL:
                del self.pending[key]
        if not data.startswith(FRAGMENT_MAGIC):
            return data
        if len(data) < _FRAGMENT.size:
            return None
        magic, digest, index, count, total = _FRAGMENT.unpack_from(data)
        if magic != FRAGMENT_MAGIC or not 2 <= count <= total or index >= count or not 1 <= total <= MAX_FRAME:
            return None
        piece = data[_FRAGMENT.size:]
        if not piece or len(piece) >= total:
            return None
        key = (sender, path, digest, total)
        if key not in self.pending:
            if len(self.pending) >= 48:
                oldest = min(self.pending, key=lambda k: self.pending[k]["time"])
                del self.pending[oldest]
            self.pending[key] = {"time": now, "count": count, "pieces": {}}
        row = self.pending[key]
        if row["count"] != count:
            del self.pending[key]
            return None
        prior = row["pieces"].get(index)
        if prior is not None and prior != piece:
            del self.pending[key]
            return None
        if prior is None:
            row["time"] = now
        row["pieces"][index] = piece
        if sum(len(value) for value in row["pieces"].values()) > total:
            del self.pending[key]
            return None
        if len(row["pieces"]) != count:
            return None
        frame = b"".join(row["pieces"][i] for i in range(count))
        del self.pending[key]
        if len(frame) != total or blake2s(frame, digest_size=8).digest() != digest:
            return None
        # Do not suppress a later complete replay: Arcade's retry may need
        # the receiver to ACK again when its previous ACK was lost.
        return frame


class RagtimeTransport:
    """Adapter for ArcadeService's broadcast transport contract.

    ArcadeService can call send() from HTTP/Qt/retry threads. All Ragtime
    calls happen on its plugin thread through call_soon. One App record is
    outstanding at a time to respect the 8-message plugin queue. Repeated
    Arcade retries of a queued frame are coalesced until Ragtime reports it
    transmitted or rejected.
    """

    supports_compact = False  # use complete, independently attributable frames
    host_managed_hands = True  # Ragtime owns timing, identity and channel assignment
    hand_channels = 40

    @property
    def supports_hands(self):
        return bool(getattr(self.plugin, "hands", False) and hasattr(self.plugin, "raise_hand"))
    cwid_active = True         # Ragtime/host already identifies each D2G burst
    cwid_warning = None

    def __init__(self, plugin):
        self.plugin = plugin
        # When both stations run the current plugin, Ragtime App attribution
        # removes redundant callsigns and two-player roster bytes.
        # Disable for peers on pre-short-wire Radio Arcade builds.
        self.compact_game_frames = True
        self.on_frame = lambda frame: None
        self.on_frame_with_ref = lambda frame, ref: self.on_frame(frame)
        self._hand_handler = lambda kind, data: None
        self.on_send_status = lambda status: None
        self.on_status = lambda state, peer: None
        self.closed = threading.Event()
        self.closed.set()
        self._lock = threading.Lock()
        self._waiting = deque()
        self._known = set()
        self._active = None
        self._parts = None
        self._part_token = None
        self._part_index = 0
        self._path = "broadcast"
        self._to = None
        self._notice = None
        self._reassembler = Reassembler()
        self._stopped = False
        # The game outbox measures retries from local enqueue time. Give a
        # delayed RF transmission time to elicit a response before retrying.
        self._retry_grace_until = 0.0
        self._pending_cq = None
        self._pending_cq_started = None
        self._pending_cq_legacy = False
        self._cq_retry_timer = None
        from .airtime_status import AirtimeWait
        self._airtime_wait = AirtimeWait(plugin, lambda message: self.on_send_status(message))
        self._debug_file = None
        if os.environ.get("RAGTIME_ARCADE_DEBUG") == "1":
            self._debug_file = Path(os.environ.get("RAGTIME_DATA_DIR", ".")) / "bridge-transport.log"

    def _trace(self, *values):
        if self._debug_file is None:
            return
        try:
            with self._debug_file.open("a", encoding="utf-8") as stream:
                print("%.3f" % time.time(), *values, file=stream, flush=True)
        except OSError:
            pass

    def arcade_queue_idle(self):
        """Require Ragtime's broadcast-ready signal, not just an empty App queue.

        This honours channel holds and host-down state. Ragtime still arbitrates
        actual RF activity and airtime budgets after the App request arrives.
        """
        link=self.plugin.transport
        if link is None or not link.broadcast_ready or not link.host_up:
            return False
        # Only used for optional score gossip. Reserve airtime for moves
        # and replies; do not gate interactive sends with this heuristic.
        left = getattr(link, "seconds_left", None)
        raw = getattr(link, "raw", {}) or {}
        unrestricted = getattr(link, "unrestricted", raw.get("budget", {}).get("unrestricted", False))
        if not unrestricted and left is not None and left <= 20:
            return False
        with self._lock:
            return (not self._waiting and self._active is None
                    and self._pending_cq is None and not self._stopped)

    def retry_min_delay(self) -> float:
        return 30.0

    def app_retries_ready(self):
        """Do not spend reliable-game retry attempts while Ragtime owns a send.

        Ragtime's queued/accepted send is not evidence of RF delivery; the
        SQLite outbox increments attempts in due_outgoing(), even when this
        adapter suppresses a duplicate frame. Only poll retries once the
        adapter has finished transmitting the prior outstanding message.
        """
        link = self.plugin.transport
        if not self.plugin.ready or link is None or not link.host_up or not link.broadcast_ready:
            return False
        left = getattr(link, "seconds_left", None)
        budget = (getattr(link, "raw", {}) or {}).get("budget") or {}
        unrestricted = getattr(link, "unrestricted", budget.get("unrestricted", False))
        if not unrestricted and isinstance(left, (int, float)) and left < 10:
            return False
        clock = getattr(self.plugin, "_clock", time.monotonic)
        if clock() < self._retry_grace_until:
            return False
        with self._lock:
            return not (self._stopped or self._active is not None or
                        self._waiting or self._pending_cq is not None)

    def send(self, frame: bytes) -> None:
        frame = bytes(frame)
        if not frame or len(frame) > MAX_FRAME:
            raise ValueError("invalid Radio Arcade frame length")
        # Reject malformed frames before consuming Ragtime's airtime.
        decode(frame)
        with self._lock:
            if self._stopped:
                raise OSError("Ragtime plugin has stopped")
            if frame in self._known:
                return
            if len(self._waiting) + (self._active is not None) >= MAX_PENDING:
                raise OSError("Ragtime plugin outgoing queue is full")
            self._known.add(frame)
            self._waiting.append(frame)
            self._trace("queue", getattr(decode(frame), "kind", "?"), len(frame), "waiting", len(self._waiting), "active", bool(self._active))
        self.plugin.call_soon(self._drain)

    def set_hand_handler(self, callback):
        self._hand_handler = callback

    def send_roll_call(self, frame, tag, channels, delay_s=3.0, *, legacy=False):
        if not self.supports_hands:
            raise ValueError("Ragtime Hands are not enabled")
        packet = decode(bytes(frame))
        if (not isinstance(packet, Packet) or packet.kind != Kind.ROLL_CALL
                or packet.destination != "*" or packet.session != 0
                or packet.sequence == 0 or packet.revision != 0
                or packet.payload != encode_request(int(round(delay_s*10)), channels)):
            raise ValueError("invalid Ragtime CQ envelope")
        with self._lock:
            if self._pending_cq is not None:
                raise ValueError("A CQ is already waiting for Ragtime")
            self._pending_cq = bytes(frame)
            self._pending_cq_started = time.monotonic()
            self._pending_cq_legacy = bool(legacy)
        try:
            self.send(frame)
        except Exception:
            with self._lock:
                self._pending_cq = None
                self._pending_cq_started = None
                self._pending_cq_legacy = False
            raise

    def _end_pending_cq(self, reason):
        frame = self._pending_cq
        self._pending_cq = None
        self._pending_cq_started = None
        self._pending_cq_legacy = False
        if self._cq_retry_timer is not None:
            self._cq_retry_timer.cancel()
            self._cq_retry_timer = None
        if frame:
            self._hand_handler("end", {"round": decode(frame).sequence,
                                       "outcome": reason})

    def _retry_cq(self):
        self._cq_retry_timer = None
        frame = self._pending_cq
        if not frame or self._stopped:
            return
        if not self.supports_hands:
            self._end_pending_cq("no_hands")
            return
        if (self._pending_cq_started is None
                or time.monotonic() - self._pending_cq_started >= 120):
            self._end_pending_cq("retry_timeout")
            return
        try:
            self.send(frame)
        except (OSError, ValueError, RuntimeError) as exc:
            self._end_pending_cq("retry_failed")
            self.plugin.log("Radio Arcade CQ retry failed:", exc)

    def _wait_cq(self, packet, outgoing):
        # A rejected send has not transmitted. Missing host Hands capability
        # is not channel congestion; five-second retries never fix it.
        reason = outgoing.reason or "unavailable"
        if reason == "hands_unavailable":
            # Hands answer a CQ; they are not the CQ itself. Ragtime
            # refuses to open the Hands response window before a decoded
            # REF. Only after the operator explicitly calls CQ, fall back
            # to exactly one normal public CQ that needs no Hands window.
            # Peers answer that CQ using directed game invitations.
            fallback = encode(Packet(packet.game, Kind.CQ_REQUEST, 0, 0, 0,
                                     self.plugin.call, "*"))
            self._end_pending_cq("fallback_no_ref")
            self._finish()
            try:
                self.send(fallback)
            except (OSError, ValueError, RuntimeError) as exc:
                self.plugin.log("Radio Arcade normal CQ fallback failed:", exc)
                self._hand_handler("plain", {"outcome": "failed", "reason": str(exc)})
                return
            self._hand_handler("plain", {"outcome": "pending"})
            return
        if reason in ("no_hands", "bad_hands"):
            self._end_pending_cq(reason)
            self._finish()
            return
        elapsed = time.monotonic() - (self._pending_cq_started or time.monotonic())
        if elapsed >= 120:
            self._end_pending_cq("retry_timeout")
            self._finish()
            return
        delay = min(max(0.0, 120 - elapsed), max(5.0, float(outgoing.after_s or 0)))
        self._hand_handler("waiting", {"round": packet.sequence, "reason": reason,
                                        "after_s": delay})
        self._finish()
        if self._cq_retry_timer is None and not self._stopped:
            self._cq_retry_timer = self.plugin.after(delay, self._retry_cq)

    def send_hand(self, message, tag, delay_s, channel, payload):
        if not self.supports_hands or not getattr(message.hands, "can_raise", False):
            return False
        def state(raised):
            if raised.state in ("sent", "dropped", "refused"):
                self._hand_handler("reply", {"outcome": raised.state, "reason": raised.reason})
        try:
            self.plugin.raise_hand(message, value=ragtime_hand_value(payload), on_state=state)
        except (ValueError, RuntimeError, OSError) as exc:
            self.plugin.log("Radio Arcade Hand refused:", exc)
            return False
        return True

    def _select_path(self, frame: bytes):
        packet = decode(frame)
        destination = packet.destination if isinstance(packet, Packet) else "*"
        partner = self.plugin.partner
        if (partner and destination == partner and
                self.plugin.partner_has_app is True and
                self.plugin.transport.session_up):
            return "session", partner
        return "broadcast", destination if destination != "*" else None

    @staticmethod
    def _invitation_notice(frame):
        from .wire import Kind
        packet = decode(frame)
        if not isinstance(packet, Packet) or packet.kind != Kind.INVITE:
            return None
        try:
            from .games.base import builtin_registry
            title = builtin_registry(load_plugins=False).by_id(packet.game).name
        except ValueError:
            title = "Radio Arcade"
        notice = "invites %s to %s" % (packet.destination, title)
        if len(notice.encode("utf-8")) > 48:
            notice = "invites %s to a game" % packet.destination
        return notice

    def _drain(self):
        if self._stopped or not self.plugin.ready or self._active is not None:
            self._trace("drain blocked", "stopped", self._stopped, "ready", self.plugin.ready, "active", bool(self._active))
            return
        transport = self.plugin.transport
        if transport is None or not transport.host_up:
            self._trace("drain transport down")
            return
        with self._lock:
            if not self._waiting:
                return
            self._active = self._waiting.popleft()
        try:
            self._path, self._to = self._select_path(self._active)
            # Native Ragtime cards already announce the invitation in chat.
            # Suppress the older App-note as it otherwise adds duplicate
            # (sometimes repeated on retry) text lines beside the card.
            # A legacy receiver's plugin still posts its own text fallback.
            self._notice = (
                None if getattr(self.plugin, "has_cards", False)
                else self._invitation_notice(self._active)
            )
            packet = decode(self._active)
            if isinstance(packet, Packet) and packet.kind == Kind.ROLL_CALL:
                if not self.supports_hands or (
                        len(self._active) if self._pending_cq_legacy else 3
                ) > self.plugin.room("broadcast", hands=True):
                    raise ValueError("Hand CQ unavailable in Ragtime")
                # Compact only the *on-air* App data. _active remains a v6
                # packet so queued/started/end callbacks, retries, round IDs,
                # and the sender-side engine retain their existing semantics.
                self._parts = [self._active if self._pending_cq_legacy
                               else encode_compact_cq(packet.game)]
            else:
                short = (compact_game_packet(packet)
                         if (self.compact_game_frames and self._path == "broadcast"
                             and isinstance(packet, Packet) and packet.kind != Kind.CQ_REQUEST
                             and self._to == (
                                 None if packet.destination == "*" else packet.destination))
                         else None)
                candidate = short if short is not None and len(short) <= self.plugin.room(self._path, self._notice) else self._active
                self._parts = fragment(candidate, self.plugin.room(self._path, self._notice))
            self._part_index = 0
            self._trace("drain", getattr(decode(self._active), "kind", "?"), "parts", len(self._parts), "path", self._path, "room", self.plugin.room(self._path))
            self._send_part()
        except Exception as exc:
            self.plugin.log("Radio Arcade send preparation failed:", exc)
            self._fail_roll("unavailable")
            self._finish()

    def _send_part(self):
        part = self._parts[self._part_index]
        # Game invitations are explicit operator actions; request start only
        # on an initial invitation, not on automatic acknowledgments.
        from .wire import Kind
        pkt = decode(self._active)
        start = isinstance(pkt, Packet) and pkt.kind == Kind.INVITE and self._part_index == 0
        self._part_token = object()
        token = self._part_token
        self._trace("send part", self._part_index, "kind", getattr(pkt, "kind", "?"), "bytes", len(part))
        try:
            if isinstance(pkt, Packet) and pkt.kind == Kind.ROLL_CALL:
                delay, channels = decode_request(pkt.payload)
                def heard(hand):
                    if token is self._part_token and hand.sender:
                        self._hand_handler("heard", {"round": pkt.sequence, "sender": hand.sender,
                                                     "value": hand.value, "snr": hand.snr})
                def ended(out):
                    if token is self._part_token:
                        self._pending_cq = None
                        self._pending_cq_started = None
                        self._pending_cq_legacy = False
                        self._hand_handler("end", {"round": pkt.sequence, "outcome": out.hands_outcome})
                        self._finish()
                self.plugin.send(part, path="broadcast", hands={"delay_s": delay / 10, "channels": channels},
                                 on_state=lambda out: self._sent_part(token, out),
                                 on_hand=heard, on_hands_end=ended)
                return
            self.plugin.send(part, path=self._path, to=self._to, start=start,
                             notice=self._notice if self._part_index == 0 else None,
                             on_state=lambda out: self._sent_part(token, out))
        except Exception as exc:
            self.plugin.log("Radio Arcade Ragtime send refused:", exc)
            self._fail_roll("refused")
            if isinstance(pkt, Packet) and pkt.kind == Kind.CQ_REQUEST:
                self._hand_handler("plain", {"outcome": "failed", "reason": str(exc)})
            self._finish()

    def _fail_roll(self, outcome):
        if self._active:
            packet = decode(self._active)
            if isinstance(packet, Packet) and packet.kind == Kind.ROLL_CALL:
                self._end_pending_cq(outcome)

    @staticmethod
    def _describe_send_state(outgoing):
        state = outgoing.state
        if state == "queued":
            why = outgoing.why
            if why == "budget":
                remaining = outgoing.after_s
                return ("Waiting for Ragtime airtime budget · about %d min %d sec"
                        % (int(remaining) // 60, int(remaining) % 60)
                        if isinstance(remaining, (int, float)) and remaining > 0
                        else "Waiting for Ragtime airtime budget")
            if why == "held":
                return ("Ragtime transmission held · " +
                        str(outgoing.held or "station hold").replace("_", " "))
            if why == "session":
                return "Ragtime session busy · message queued"
            return "Waiting for channel / next Ragtime burst"
        if state == "rejected":
            return "Ragtime did not send · " + str(outgoing.reason or "rejected").replace("_", " ")
        if outgoing.gone:
            return "Ragtime transmitted game packet"
        return ""

    def _sent_part(self, token, outgoing):
        self._trace("send-state", outgoing.id, outgoing.state, "reason", outgoing.reason, "why", outgoing.why, "held", outgoing.held, "active", bool(self._active))
        if token is not self._part_token or self._active is None:
            return  # stale delivered/sealed notification for an earlier send
        # This is Ragtime's own state and budget estimate, not a fabricated
        # estimate based on Arcade's local queue. It applies to *every*
        # game message, not only the Hands CQ.
        if outgoing.state == "queued" and outgoing.why == "budget":
            self._airtime_wait.queued(outgoing.after_s)
        else:
            self._airtime_wait.clear()
            self.on_send_status(self._describe_send_state(outgoing))
        if outgoing.state == "rejected" or outgoing.lost:
            packet = decode(self._active)
            if (isinstance(packet, Packet) and packet.kind == Kind.ROLL_CALL
                    and outgoing.state == "rejected" and not outgoing.gone
                    and outgoing.retry in ("when_ready", "after")):
                self._wait_cq(packet, outgoing)
                return
            self.plugin.log("Radio Arcade send rejected:", outgoing.reason,
                            "retry:", outgoing.retry)
            self._fail_roll(outgoing.reason or "lost")
            if isinstance(decode(self._active), Packet) and decode(self._active).kind == Kind.CQ_REQUEST:
                self._hand_handler("plain", {"outcome": "failed", "reason": outgoing.reason})
            self._finish()
        elif outgoing.state == "queued":
            pkt = decode(self._active)
            if isinstance(pkt, Packet) and pkt.kind == Kind.CQ_REQUEST:
                self._hand_handler("plain", {"outcome": "queued",
                    "why": outgoing.why, "held": outgoing.held,
                    "after_s": outgoing.after_s})
            if isinstance(pkt, Packet) and pkt.kind == Kind.ROLL_CALL:
                self._hand_handler("queued", {"round": pkt.sequence,
                    "why": outgoing.why, "held": outgoing.held,
                    "after_s": outgoing.after_s})
        elif outgoing.gone:
            if outgoing.state == "transmitted":
                clock = getattr(self.plugin, "_clock", time.monotonic)
                self._retry_grace_until = max(self._retry_grace_until, clock() + 30.0)
            pkt = decode(self._active)
            if isinstance(pkt, Packet) and pkt.kind == Kind.CQ_REQUEST:
                self._hand_handler("plain", {"outcome": "on_air"})
            if isinstance(pkt, Packet) and pkt.kind == Kind.ROLL_CALL:
                self._hand_handler("started", {"round": pkt.sequence, "game_id": pkt.game})
                return  # wait for the host's hands.end before draining the queue
            self._part_index += 1
            if self._part_index < len(self._parts):
                self._send_part()
            else:
                self._finish()

    def _finish(self):
        self._airtime_wait.clear()
        with self._lock:
            if self._active is not None:
                self._known.discard(self._active)
            self._active = None
            self._parts = None
            self._part_token = None
            self._notice = None
            self._part_index = 0
        self._trace("finished part", "remaining", len(self._waiting))
        self._drain()

    def received(self, message) -> None:
        if self._stopped or not message.data:
            return
        sender = message.sender
        try:
            station_name(sender)
            frame = self._reassembler.receive(sender, message.data, message.path)
            if frame is None:
                return
            compact_received = frame.startswith(CQ_MAGIC)
            if compact_received:
                # The v1 inner CQ is three bytes. Its identity, round, delay,
                # channels and purpose are authenticated/validated by Ragtime.
                # Do not accept compact CQs on private/sealed or fragmented
                # transports, nor ones lacking a real Hands window.
                game = decode_compact_cq(frame)
                window = getattr(message, "hands", None)
                if (message.path != "broadcast" or message.to or message.sealed
                        or window is None or not 1 <= window.round <= 65535):
                    return
                delay_s = window.delay_s
                channels = window.channels
                if (not isinstance(delay_s, (float, int))
                        or not isinstance(channels, int)
                        or isinstance(channels, bool) or channels not in (8, 20, 40)):
                    return
                delay = int(round(delay_s * 10))
                if abs(delay_s * 10 - delay) > 0.01:
                    return
                payload = encode_request(delay, channels)
                frame = encode(Packet(game, Kind.ROLL_CALL, 0, window.round, 0,
                                      sender, "*", payload))
            if frame and frame[0] == SHORT_GAME_MAGIC:
                if message.path != "broadcast":
                    return
                # Ragtime authenticates 'from' and labels directed traffic
                # with 'to'. Reconstitute a canonical full v6 packet before
                # the game engine, cards, or spectator observer sees it.
                packet = expand_game_packet(
                    frame, sender=sender, recipient=message.to or "*")
                frame = encode(packet)
            else:
                packet = decode(frame)
            if isinstance(packet, Packet) and packet.kind == Kind.LIVE_SUBMISSION:
                from .live_rx_diagnostics import trace as trace_live_rx
                trace_live_rx('ragtime_app_record',group='D2G',callsign=sender,
                              code=f'{packet.session:04X}')
            # The outer App sender is authenticated by Ragtime's record header;
            # never accept a contradictory Radio Arcade sender claim.
            if isinstance(packet, Packet):
                if packet.source != sender:
                    return
                if message.to and packet.destination != message.to:
                    return
            else:
                # Compact frames need a known roster; this bridge never sends
                # them, but permit peers that do when attribution is possible.
                return
            window = getattr(message, "hands", None)
            ref = ({"id": message, "snr": message.snr}
                   if window and window.can_raise and packet.kind == Kind.ROLL_CALL
                   and (frame == message.data or compact_received)
                   and message.path == "broadcast" else None)
            if isinstance(packet,Packet) and packet.kind==Kind.LIVE_SUBMISSION:
                ref={"snr":getattr(message,"snr",None)}
            if self._cq_retry_timer is not None and self._pending_cq is not None:
                self._cq_retry_timer.cancel()
                self._cq_retry_timer = None
                self._retry_cq()
            # Discovery and spectators see only attributed, reassembled
            # broadcast App frames. Never let a sealed/session-only record
            # masquerade as an overheard invitation.
            observer = getattr(self, "on_overheard", None)
            if observer and message.path == "broadcast":
                observer(frame, packet, message.path)
            if ref is not None:
                self.on_frame_with_ref(frame, ref)
            else:
                self.on_frame(frame)
        except (ValueError, KeyError, IndexError) as exc:
            self.plugin.log("Ignored invalid Arcade App record:", exc)

    def transport_changed(self, transport) -> None:
        self._trace("transport", transport.host_up, "ready", transport.broadcast_ready, "held", transport.broadcast_held, "budget", transport.seconds_left)
        if transport.host_up:
            self.closed.clear()
            self.on_status("online", None)
            self._drain()
        else:
            self.closed.set()
            self.on_status("offline", None)

    def close(self) -> None:
        self._airtime_wait.clear()
        with self._lock:
            self._stopped = True
            self._waiting.clear()
            self._known.clear()
        self._pending_cq = None
        self._pending_cq_started = None
        self._pending_cq_legacy = False
        if self._cq_retry_timer is not None:
            self._cq_retry_timer.cancel()
            self._cq_retry_timer = None
        self.closed.set()

    def set_status_handler(self, callback):
        self.on_status = callback
        self.on_status("offline" if self.closed.is_set() else "online", None)


class RagtimeWebController:
    """Create the existing browser UI without granting it modem ownership."""

    @staticmethod
    def create(settings, engine, active):
        from .web import WebController

        class Controller(WebController):
            def _configure(self, data):
                # No independent host, callsign, group, or PTT configuration.
                raise ValueError("Ragtime owns the radio and station settings; configure them in Ragtime.")

            def _command(self, data):
                if data.get("command") == "configure_discovery":
                    # Embedded browser shares the plugin's live settings, never
                    # the standalone application's settings file.
                    self.engine.configure_discovery(auto_reply=data.get("auto_reply"),
                        status=data.get("status"), games=data.get("games"), legacy_cq=False)
                    return {"ok": True}
                return super()._command(data)
            def dispatch(self, method, path, body=b""):
                # Polling is not operator activity. Deliberate actions are.
                if method == "POST" and not path.startswith("/api/settings"):
                    active()
                return super().dispatch(method, path, body)

        return Controller(settings, service_factory=lambda _: engine)




def notice_session_id(message, engine):
    """Resolve a clicked Ragtime App notice to a locally known game.

    Ragtime gives back the *exact* record bytes (including our fragment
    envelope), not a game ID. Only navigate to a table already in our local
    state; never create a game or send anything just because a line was
    clicked. Broadcasts about games we do not hold open the lobby instead.
    """
    if engine is None:
        return None
    frame = getattr(message, "data", b"")
    if not isinstance(frame, bytes) or not frame:
        return None
    if frame.startswith(FRAGMENT_MAGIC):
        if len(frame) < _FRAGMENT.size:
            return None
        _, _, index, count, total = _FRAGMENT.unpack_from(frame)
        if index != 0 or not 2 <= count <= total <= MAX_FRAME:
            return None
        frame = frame[_FRAGMENT.size:]
        if not frame or len(frame) >= total:
            return None
    try:
        record = (expand_game_packet(frame, sender=message.sender,
                                     recipient=message.to or "*")
                  if frame[0] == SHORT_GAME_MAGIC else decode(frame))
    except (ValueError, KeyError, IndexError):
        return None
    # Compact frames contain only a 32-bit session suffix: do not guess if
    # several tables might share it. Current Arcade notices are full INVITEs.
    if not isinstance(record, Packet):
        return None
    if record.source != getattr(message, "sender", None):
        return None
    if getattr(message, "to", None) and record.destination != message.to:
        return None
    try:
        session = engine.session(record.session)
    except (KeyError, ValueError):
        return None
    if session["game_id"] != record.game:
        return None
    participants = session.get("players", []) + session.get("invited", [])
    if record.source not in participants:
        return None
    return session["id"]


class RagtimeArcade:
    """Plugin lifecycle, native Qt window (if available), and browser fallback."""

    def __init__(self, plugin, *, data_dir=None, enable_web=True):
        self.plugin = plugin
        self.data_dir = Path(data_dir or plugin.data_dir or ".").resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.enable_web = enable_web
        self._legacy_wire_path = self.data_dir / "legacy-ragtime-wire.json"
        try:
            self.legacy_game_wire = json.loads(self._legacy_wire_path.read_text()) is True
        except (OSError, ValueError):
            self.legacy_game_wire = False
        self.transport = RagtimeTransport(plugin)
        self.transport.compact_game_frames = not self.legacy_game_wire
        self.engine = None
        self.legacy_listener = None
        self.spectators = None
        self._watch_card_state = {}
        self.controller = None
        self.server = None
        self.server_thread = None
        self.window = None
        self.qt_app = None
        self._last_note = 0.0
        # Last observed (status, current player, revision) per session. Turn
        # notices are emitted only on a transition into our turn.
        self._turn_notice_state = {}
        self._turn_notice_lock = threading.Lock()
        # One stable chat card per game and chat tab. Ragtime updates a card
        # in place by ID, so a move changes the existing game card rather
        # than appending a new line for every revision.
        self._card_state = {}
        self._card_routes = {}
        # Ragtime drops a *new* chat card within two seconds of another
        # plugin note/card, but still acknowledges the RPC. Pace our own
        # new cards; updates to an already shown card can go immediately.
        self._card_new_ids = set()
        self._card_new_after = 0.0
        self._card_new_queue = {}
        self._card_queue_timer = None
        self._station_menus = {}
        from .ragtime_tabs import NativeArcadeTabs
        self.tabs = NativeArcadeTabs(plugin, self)
        from .world_globus import WorldGlobus
        self.world_globus = WorldGlobus(plugin, self)
        from .geo_challenge_ragtime import GeoChallengeRagtime
        self.geo_challenge = GeoChallengeRagtime(plugin, self)
        plugin.on_ready(self._ready)
        plugin.on_message(lambda message: self.transport.received(message))
        plugin.on_transport(self._transport)
        plugin.on_station(self._station)
        plugin.on_menu(self._menu)
        plugin.on_window_raise(self.raise_window)
        if hasattr(plugin, "on_notice_opened"):  # Ragtime Python SDK 1.4+
            plugin.on_notice_opened(self._notice_opened)
        if hasattr(plugin, "on_card_clicked"):  # Ragtime Python SDK 1.6+
            plugin.on_card_clicked(self._card_clicked)
        plugin.on_session(self._session)
        plugin.on_limits(lambda limits: self.transport._drain())
        plugin.on_shutdown(self.shutdown)

    def _ready(self):
        self.world_globus.bind()  # Host capability may be negotiated at hello.
        self.geo_challenge.bind()
        self._create_engine()
        # Ragtime permits at most 12 submenu entries. The full catalog lives
        # in the native Arcade lobby; the station menu is a quick-access list.
        from .ragtime_tabs import NATIVE_GAMES
        quick_games = set(NATIVE_GAMES) | {
            "scorched-earth", "battleship-classic", "sea-warfare",
        }
        games = []
        if self.engine:
            games = [{"id": "game:" + info.key, "label": info.name}
                     for info in self.engine.catalog()
                     if info.max_players >= 2 and info.clients
                     and info.key in quick_games][:12]
        self.plugin.set_menu([
            {"id": "open", "label": "Open Radio Arcade"},
            {"id": "web", "label": "Open Radio Arcade in browser"},
            {"id": "geo", "label": "Globus Geography · Solo (offline)"},
            {"id": "invite", "label": "Invite to a game", "needs": "any", "items": games},
            {"id": "ragchew", "label": "Ask for a ragchew", "needs": "broadcast"},
        ])
        self.tabs.ready()
        self._restore_action_cards()

    def _restore_action_cards(self):
        """Restore a few actionable chat shortcuts after Ragtime restarts.

        Cards are local chat UI, not saved game packets. Without republishing
        them, a returning player with a pending turn loses the convenient
        one-click entry point until another radio event arrives. Only restore
        actionable tables, capped to avoid flooding a busy chat history.
        """
        if self.engine is None or not self._card_capable():
            return
        actionable = [
            row for row in self.engine.sessions()
            if not row.get("archived") and not row.get("hidden")
            and (
                (row.get("status") == "invited"
                 and row.get("coordinator") != self.plugin.call)
                or (row.get("status") == "active"
                    and row.get("current_player") == self.plugin.call)
                or row.get("pending_action")
            )
        ]
        for row in actionable[:5]:
            self._publish_session_card(row)

    def _send_status_changed(self, status):
        if status != self.tabs.send_feedback:
            self.tabs.send_feedback = status
            if self.tabs.available():
                self.plugin.call_soon(self.tabs.changed)

    def set_legacy_game_wire(self, legacy):
        """Opt into full v6 packets when playing an older Ragtime plugin."""
        self.legacy_game_wire = bool(legacy)
        self.transport.compact_game_frames = not self.legacy_game_wire
        try:
            self._legacy_wire_path.write_text(json.dumps(self.legacy_game_wire) + "\n")
        except OSError as exc:
            self.plugin.log("Cannot persist Radio Arcade compatibility mode:", exc)

    def _create_engine(self):
        if self.legacy_listener is not None:
            self.legacy_listener.close()
            self.legacy_listener = None
        self.geo_challenge.stop()
        if self.world_globus.session_id:
            self.world_globus.disable()  # New station/engine must not reuse prior game overlay.
        if not self.plugin.call:
            self.plugin.log("Radio Arcade waits for a station callsign in Ragtime.")
            return
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.transport = RagtimeTransport(self.plugin)
        self.transport.compact_game_frames = not self.legacy_game_wire
        self.transport.on_send_status = self._send_status_changed
        self._match_prefs_path = self.data_dir / ("match-games-" + self.plugin.call + ".json")
        try:
            reply_games = json.loads(self._match_prefs_path.read_text())
            if not isinstance(reply_games, list) or not all(isinstance(g, str) for g in reply_games):
                reply_games = None
        except (OSError, ValueError):
            reply_games = None
        self.engine = ArcadeService(self.plugin.call, self.transport,
                    store=SessionStore(self.data_dir / ("arcade-" + self.plugin.call + ".db")),
                    discovery_legacy_cq=False, discovery_games=reply_games)
        self.engine.station_locator=lambda:self.plugin.locator
        from .spectator import SpectatorMonitor
        self.spectators = SpectatorMonitor(
            self.plugin.call,
            self.data_dir / ("spectators-" + self.plugin.call + ".db"),
            self.engine.registry, on_change=self._spectator_changed)
        self.spectators.engine.subscribe(
            lambda event: self.plugin.call_soon(self.tabs.watch_changed, event.session))
        self.transport.on_overheard = self.spectators.receive
        self._watch_card_state.clear()
        with self._turn_notice_lock:
            self._turn_notice_state = {
                row["id"]: (row.get("status"), row.get("current_player"), row.get("revision"))
                for row in self.engine.sessions()
            }
        self._card_state.clear()
        self._card_routes.clear()
        self._card_new_ids.clear()
        self._card_new_after = 0.0
        self._card_new_queue.clear()
        if self._card_queue_timer is not None:
            self._card_queue_timer.cancel()
            self._card_queue_timer = None
        self.engine.subscribe(self._engine_event)
        # Optional stream-side read-only compatibility for native RAGAMES
        # submissions. Never instantiates a second transmitting engine.
        if os.getenv('RADIO_ARCADE_LEGACY_RX_ENABLED') == '1':
            from .live_legacy_listener import LegacyLiveListener
            try:
                self.legacy_listener = LegacyLiveListener(
                    self._legacy_live_frame,
                    host=os.getenv('RADIO_ARCADE_LEGACY_RX_HOST', '127.0.0.1'),
                    command_port=int(os.getenv('RADIO_ARCADE_LEGACY_RX_COMMAND_PORT', '8300')),
                    kiss_port=int(os.getenv('RADIO_ARCADE_LEGACY_RX_KISS_PORT', '8100')))
            except (ValueError, OSError) as exc:
                self.plugin.log('Read-only legacy receive listener unavailable:', exc)
        settings = Settings(callsign=self.plugin.call, transport="broadcast",
                            host="Ragtime", group="RAGTIME",
                            tx_enabled=True, station_id_mode="auto")
        self.controller = RagtimeWebController.create(settings, self.engine,
                                                       lambda: self.plugin.call_soon(self.plugin.operator_active))
        if self.enable_web:
            from .web import make_server
            from urllib.parse import urlsplit
            self.server = make_server(self.controller, "127.0.0.1", 0)
            base_handler = self.server.RequestHandlerClass

            class LocalOnlyHandler(base_handler):
                def _allowed(self):
                    # Do not let an unrelated browser origin use the
                    # unauthenticated localhost controller to key the radio.
                    host = self.headers.get("Host", "")
                    origin = self.headers.get("Origin")
                    try:
                        host_url = urlsplit("http://" + host)
                        source_url = urlsplit(origin) if origin else None
                        allowed = (host_url.hostname in ("127.0.0.1", "localhost", "::1")
                                   and host_url.port == self.server.server_port)
                        if source_url is not None:
                            allowed = (allowed and source_url.scheme in ("http", "https")
                                       and source_url.hostname in ("127.0.0.1", "localhost", "::1")
                                       and source_url.port == self.server.server_port)
                    except ValueError:
                        allowed = False
                    return allowed

                def _enforce_local(self):
                    if self._allowed():
                        return True
                    self._send(403, b'{"error":"Request origin is not Radio Arcade localhost"}',
                               "application/json; charset=utf-8")
                    return False

                def do_POST(self):
                    if self._enforce_local():
                        return super().do_POST()

                def do_GET(self):
                    if self._enforce_local():
                        return super().do_GET()

            self.server.RequestHandlerClass = LocalOnlyHandler
            self.server_thread = threading.Thread(target=self.server.serve_forever,
                                                  daemon=True, name="arcade-ragtime-web")
            self.server_thread.start()
            self.plugin.log("Radio Arcade: http://127.0.0.1:%s/" % self.server.server_port)
        if self.plugin.transport is not None:
            self.transport.transport_changed(self.plugin.transport)

    def _spectator_changed(self, sid):
        # Invites/accepts are discovery events, not received invitations.
        self.plugin.call_soon(self._publish_watch_card, sid)
        self.plugin.call_soon(self.tabs.watch_changed, sid)

    def _publish_watch_card(self, sid):
        monitor = self.spectators
        candidate = monitor.candidate(sid) if monitor else None
        if not candidate or not self._card_capable():
            return
        key = (candidate["inviter"], candidate["invitee"], candidate["accepted"],
               candidate["watching"], candidate["cancelled"])
        if self._watch_card_state.get(sid) == key:
            return
        self._watch_card_state[sid] = key
        from .ragtime_tabs import ARCADE
        headline = ("OVERHEARD · CANCELLED" if candidate["cancelled"] else
                    "WATCHING · READ ONLY" if candidate["watching"] else
                    "OVERHEARD · NOT YOUR INVITE")
        if candidate["cancelled"]:
            status = "Cancelled"
        elif candidate["accepted"]:
            status = "Accepted" if not candidate["watching"] else "Watching"
        else:
            status = "Invite overheard" if not candidate["watching"] else "Waiting for game"
        card = self._card_picture(
            candidate["game"], headline,
            candidate["inviter"] + " → " + candidate["invitee"],
            "INVITER → INVITEE", sid[-4:], ARCADE["blue"])
        self.plugin.card(
            ("%s invited %s to %s · %s · SPECTATOR ONLY; not an invitation to you"
             % (candidate["inviter"], candidate["invitee"], candidate["game"], status))[:200],
            tab="broadcast", id="ra-watch-" + sid.lower(),
            picture=card, background="#0b111b",
            buttons=[] if candidate["cancelled"] else
                    [("view", "View · read-only")] if candidate["watching"]
                    else [("watch", "Watch game · read-only")],
        )

    def _engine_event(self, event):
        if event.name not in (
            "invitation",
            "session_updated",
            "cq_request",
            "rollcall_started", "rollcall_queued", "rollcall_waiting", "rollcall_on_air", "rollcall_response", "rollcall_finished", "rollcall_plain", "match_availability",
            "chat_message",
            "arcade_scores_updated",
            "score_gossip_countdown", "score_gossip_cancelled", "score_gossip_sent",
        ):
            return
        if event.name in ("invitation", "session_updated"):
            self.plugin.call_soon(self._refresh_station_menus)
        self.plugin.call_soon(self.tabs.changed, event.session, event.name, event.data)
        if event.name in ("session_updated", "invitation", "session_deleted"):
            # Repaint only the opt-in overlay, after the normal tab updates.
            self.plugin.call_soon(self.world_globus.changed, event.session)
        if event.name == "score_gossip_countdown":
            self.plugin.call_soon(self.tabs.gossip_started)
            return
        if event.name in ("score_gossip_cancelled","score_gossip_sent"):
            return
        if event.name == "arcade_scores_updated":
            return  # repaint native board; do not inject a chat notification
        if event.name == "match_availability":
            try:
                target = self._match_prefs_path
                temp = target.with_suffix(".tmp")
                temp.write_text(json.dumps(self.engine.discovery_games))
                temp.replace(target)
            except OSError as exc:
                self.plugin.log("Could not save reply game preferences:", exc)
            return
        if event.name == "session_updated":
            self.plugin.call_soon(
                self._turn_changed, event.session, event.data.get("session")
            )
            return
        if event.name == "invitation" and event.session:
            self.plugin.call_soon(self._remember_turn_state, event.session)
            self.plugin.call_soon(self._invitation_notice, event.session, event.data)
            return

        def note():
            now = time.monotonic()
            if now - self._last_note < 2.1:
                return
            self._last_note = now
            if event.name == "cq_request":
                sender = event.data.get("callsign")
                self.plugin.note(
                    "%s is looking for a game of %s"
                    % (sender, event.data.get("game", "Radio Arcade")),
                    tab="broadcast",
                    call=sender,
                )
            elif event.name == "chat_message":
                message = event.data.get("message", {})
                sender = message.get("sender")
                if not sender or sender == self.plugin.call:
                    return
                body = str(message.get("body", ""))
                body = " ".join(body.split())
                path = "session" if self.plugin.partner == sender else "broadcast"
                self.plugin.note(
                    ("%s (Radio Arcade): %s" % (sender, body))[:200],
                    tab=path,
                    call=sender,
                )

        self.plugin.call_soon(note)

    def _invitation_notice(self, sid, data):
        """Show an actionable invitation card, or a legacy text note."""
        if self.engine is None:
            return
        try:
            row = self.engine.session(sid)
        except (KeyError, ValueError):
            return
        if self._publish_session_card(row):
            return
        now = time.monotonic()
        if now - self._last_note < 2.1:
            return
        self._last_note = now
        sender = data.get("sender", "A station")
        title = data.get("game", "a game")
        self.plugin.note(
            "%s invited you to %s; open Radio Arcade to play" % (sender, title),
            tab="broadcast",
            call=sender if sender != "A station" else None,
        )

    def _card_capable(self):
        return bool(
            getattr(self.plugin, "has_cards", False)
            and callable(getattr(self.plugin, "card", None))
            and callable(getattr(self.plugin, "card_canvas", None))
        )

    @staticmethod
    def _card_id(sid, tab):
        value = str(sid).lower()
        if len(value) != 16 or any(ch not in "0123456789abcdef" for ch in value):
            return None
        return "ra-" + value + ("-s" if tab == "session" else "-b")

    def _card_route(self, sid, row):
        sid = str(sid)
        if sid in self._card_routes:
            return self._card_routes[sid]
        peers = [
            call
            for call in row.get("players", []) + row.get("invited", [])
            if call and call not in (self.plugin.call, "*")
        ]
        peer = peers[0] if len(peers) == 1 else row.get("coordinator")
        transport = getattr(self.plugin, "transport", None)
        path = (
            "session"
            if peer
            and self.plugin.partner == peer
            and transport is not None
            and getattr(transport, "session_up", False)
            else "broadcast"
        )
        self._card_routes[sid] = path
        return path

    def _schedule_new_card(self):
        if self._card_queue_timer is not None or not self._card_new_queue:
            return
        delay = max(0.06, self._card_new_after - self.plugin._clock() + 0.07)
        self._card_queue_timer = self.plugin.after(
            delay, self._flush_new_card
        )

    def _flush_new_card(self):
        self._card_queue_timer = None
        if not self.engine or not self._card_new_queue:
            return
        sid = next(iter(self._card_new_queue))
        del self._card_new_queue[sid]
        try:
            row = self.engine.session(sid)
        except (KeyError, ValueError):
            row = None
        if row and not row.get("archived") and not row.get("hidden"):
            self._publish_session_card(row)
        self._schedule_new_card()

    def _card_picture(self, game, headline, station, station_label, match, accent):
        """The other station is first-class; match ID is a secondary locator.

        Kept within a 320px-wide Ragtime chat card: primary game title,
        prominently readable opponent callsign, a small match badge, then
        the status. No rendering depends on the active Ragtime theme.
        """
        from .ragtime_tabs import ARCADE

        canvas = self.plugin.card_canvas(320, 122)
        canvas.pen("#29384c", 1)
        canvas.brush("#101826")
        canvas.rect(0, 0, 320, 122, radius=9)
        canvas.pen(None)
        canvas.brush(accent)
        canvas.rect(0, 0, 5, 122, radius=2)

        canvas.text_colour(ARCADE["muted"])
        canvas.font(9, bold=True, family="sans")
        canvas.text(16, 9, "RADIO ARCADE  /  GAME TABLE")
        canvas.text_colour(ARCADE["text"])
        canvas.font(17, bold=True, family="sans")
        canvas.text(16, 28, game[:24])

        canvas.text_colour(ARCADE["muted"])
        canvas.font(9, bold=True, family="sans")
        canvas.text(16, 56, station_label)
        canvas.text_colour(ARCADE["text"])
        canvas.font(18, bold=True, family="sans")
        canvas.text(16, 71, station[:14])

        # Deliberately smaller/lower-contrast than the opponent callsign.
        canvas.brush("#1b293a")
        canvas.pen("#35465c", 1)
        canvas.rect(216, 73, 91, 25, radius=6)
        canvas.text_colour(ARCADE["muted"])
        canvas.font(10, bold=True, family="sans")
        canvas.text(261, 85, "MATCH #" + match, anchor="c")

        canvas.text_colour(accent)
        canvas.font(11, bold=True, family="sans")
        canvas.text(16, 103, headline[:38])
        return canvas

    def _publish_session_card(self, row):
        """Create/update one local, actionable card for this game session.

        Returns True when native cards are supported, including when an
        unchanged card is deliberately left alone. Older Ragtime builds use
        the existing chat.note fallback instead.
        """
        if not self._card_capable() or not isinstance(row, dict) or not row.get("id"):
            return False
        if row.get("hidden"):
            # Hidden games continue processing radio, but don't republish chat
            # cards or create new attention cues for this station.
            return True
        sid = str(row["id"])
        tab = self._card_route(sid, row)
        card_id = self._card_id(sid, tab)
        if card_id is None:
            return False
        new_card = (sid, tab) not in self._card_new_ids
        if new_card and self.plugin._clock() < self._card_new_after:
            self._card_new_queue[sid] = None  # latest session fetched at send time
            self._schedule_new_card()
            return True
        state = (
            row.get("status"),
            row.get("revision"),
            row.get("current_player"),
            bool(row.get("pending_action")),
            tuple(row.get("players", ())),
            tuple(row.get("invited", ())),
            bool(row.get("archived")),
        )
        if self._card_state.get((sid, tab)) == state:
            return True
        self._card_state[(sid, tab)] = state

        from .ragtime_tabs import ARCADE, GAME_ACCENTS

        try:
            info = self.engine.registry.by_id(row["game_id"])
            game = info.name
            game_key = info.key
        except (AttributeError, KeyError, ValueError):
            game = str(row.get("game", "Radio Arcade"))
            game_key = ""
        me = self.plugin.call
        peers = list(dict.fromkeys(
            call
            for call in row.get("players", []) + row.get("invited", [])
            if call and call not in (me, "*")
        ))
        # In a multi-station game, the coordinator may be us. Never mistake
        # our own callsign for the opponent on the card or its chat link.
        peer = peers[0] if peers else None
        status = row.get("status", "")
        current = row.get("current_player")
        headline = "GAME TABLE"
        buttons = [("open", "Open game")]
        if (
            status == "invited"
            and row.get("coordinator") != me
            and me in row.get("players", [])
        ):
            text = "%s invited you to %s" % (row.get("coordinator") or "A station", game)
            headline = "GAME INVITATION"
            buttons = [("accept", "Accept"), ("open", "Open game")]
        elif status == "joining":
            text = "Invitation accepted for %s · waiting for %s" % (
                game,
                row.get("coordinator", "the host"),
            )
            headline = "WAITING FOR THE TABLE"
        elif status == "lobby":
            invited = row.get("invited", [])
            if invited:
                text = "Invitation sent to %s · %s" % (", ".join(invited), game)
                headline = "INVITATION SENT"
            else:
                text = "%s lobby · waiting for players" % game
                headline = "WAITING FOR PLAYERS"
        elif status == "active":
            if row.get("pending_action"):
                headline = "MOVE PENDING · AWAITING RADIO"
                text = "Your move in %s is awaiting radio confirmation" % game
            elif current == me:
                headline = "YOUR TURN"
                text = "Your turn in %s%s" % (game, " with " + peer if peer else "")
            else:
                headline = (current or "ANOTHER STATION").upper() + " TO MOVE"
                text = "%s to move in %s" % (current or "Another station", game)
            try:
                history = self.engine.move_history(sid)
            except (KeyError, ValueError):
                history = []
            if history and history[-1].get("revision") == row.get("revision"):
                description = history[-1].get("description", "")
                if description:
                    text += " · Last move: %s" % description
        elif status == "finished":
            headline = "GAME FINISHED"
            text = "%s finished · open the table to review" % game
        elif status == "cancelled":
            headline = "GAME CANCELLED"
            text = "%s was cancelled" % game
        elif row.get("archived"):
            headline = "GAME ARCHIVED"
            text = "%s · archived" % game
        else:
            text = "%s · %s" % (game, status or "game update")

        accent = GAME_ACCENTS.get(game_key, ARCADE["mint"])
        if status == "invited":
            accent = ARCADE["amber"]
        elif status == "active":
            accent = (
                ARCADE["mint"]
                if current == me and not row.get("pending_action")
                else ARCADE["violet"]
            )
            if row.get("pending_action"):
                accent = ARCADE["amber"]
        elif status in ("finished", "cancelled"):
            accent = ARCADE["blue"]
        match = sid[-4:].upper()
        # Give the game and opponent equal visual weight; match ID is still
        # available to distinguish parallel games with the same station.
        if status == "invited" and row.get("coordinator") != me:
            station_label = "INVITED BY"
        elif status == "lobby" and row.get("invited"):
            station_label = "INVITED STATION" if len(peers) == 1 else "INVITED STATIONS"
        elif len(peers) > 1:
            station_label = "OTHER STATIONS"
        elif peers:
            station_label = "OPPONENT"
        else:
            station_label = "YOUR STATION"
        station = (peer or me or "NO STATION")
        if len(peers) > 1:
            station += " +%d" % (len(peers) - 1)

        # A station may have several simultaneous matches of the same game
        # against the same opponent. Keep the ID in text and picture, but
        # make the opponent explicit in the accessible card text too.
        if game in text:
            text = text.replace(game, "%s · Match %s" % (game, match), 1)
        if peers and not any(call in text for call in peers):
            text += " · With " + ", ".join(peers)
        picture = self._card_picture(
            game, headline, station, station_label, match, accent
        )
        self.plugin.card(
            text[:200],
            tab=tab,
            id=card_id,
            call=peer,
            picture=picture,
            background="#0b111b",
            buttons=buttons,
        )
        if new_card:
            self._card_new_ids.add((sid, tab))
            self._card_new_after = self.plugin._clock() + 2.15
        return True

    def _card_clicked(self, tab, card_id, button):
        """Handle local chat-card actions; only Accept sends a game frame."""
        if tab == "broadcast" and isinstance(card_id, str) and card_id.startswith("ra-watch-"):
            sid = card_id[len("ra-watch-"):]
            if (len(sid) == 16 and all(c in "0123456789abcdef" for c in sid)
                    and button in ("watch", "view") and self.spectators
                    and self.spectators.watch(sid)):
                self.tabs.show_watch(sid.upper())
            return
        if self.engine is None or tab not in ("broadcast", "session"):
            return
        if (
            not isinstance(card_id, str)
            or not card_id.startswith("ra-")
            or len(card_id) != 21
        ):
            return
        suffix = "-s" if tab == "session" else "-b"
        if not card_id.endswith(suffix):
            return
        sid = card_id[3:-2]
        if len(sid) != 16 or any(ch not in "0123456789abcdef" for ch in sid):
            return
        try:
            row = self.engine.session(sid)
        except (KeyError, ValueError):
            return
        participants = set(row.get("players", []) + row.get("invited", []))
        if self.plugin.call not in participants:
            return
        if button == "accept":
            # Accept is an explicit operator action and therefore sends the
            # normal Radio Arcade ACCEPT frame. Stale cards never accept.
            if (
                row.get("status") == "invited"
                and row.get("coordinator") != self.plugin.call
                and self.plugin.call in row.get("players", [])
            ):
                try:
                    self.engine.accept_invite(sid)
                except (KeyError, ValueError, OSError, RuntimeError) as exc:
                    self.plugin.log("Radio Arcade card accept failed:", exc)
            elif row.get("status") not in ("joining", "active", "finished"):
                return
        elif button not in ("", "open"):
            return
        if not self.tabs.show_game(sid):
            self.raise_full_window(sid)

    def _remember_turn_state(self, sid):
        if not self.engine or not sid:
            return
        try:
            row = self.engine.session(sid)
        except (KeyError, ValueError):
            with self._turn_notice_lock:
                self._turn_notice_state.pop(str(sid), None)
            return
        with self._turn_notice_lock:
            self._turn_notice_state[str(sid)] = (
                row.get("status"), row.get("current_player"), row.get("revision")
            )

    def _turn_changed(self, sid, row):
        """Update the game's chat card and alert on transitions into our turn."""
        if not sid or not isinstance(row, dict):
            return
        sid = str(sid)
        if row.get("hidden"):
            with self._turn_notice_lock:
                self._turn_notice_state[sid] = (
                    row.get("status"), row.get("current_player"), row.get("revision"))
            return
        card_available = self._publish_session_card(row)
        state = (row.get("status"), row.get("current_player"), row.get("revision"))
        with self._turn_notice_lock:
            previous = self._turn_notice_state.get(sid)
            self._turn_notice_state[sid] = state
        if (
            previous is None
            or state[0] != "active"
            or state[1] != self.plugin.call
            or row.get("pending_action")
            or (previous[0] == "active" and previous[1] == self.plugin.call)
        ):
            return
        peers = [call for call in row.get("players", []) if call != self.plugin.call]
        peer = peers[0] if len(peers) == 1 else None
        in_session = bool(peer and self.plugin.partner == peer)
        path = "session" if in_session else "broadcast"
        target = self.plugin.partner if in_session else peer
        game = row.get("game", "your game")
        if not card_available:
            self.plugin.note(
                (
                    "Your turn in %s%s; open Radio Arcade to play"
                    % (game, " with " + peer if peer else "")
                ),
                tab=path,
                call=target,
            )
        # Keep a local attention cue when the game itself is not open. The
        # actionable card is in chat; the bell complements it, not airtime.
        if "game:" + sid not in getattr(self.plugin, "open_tabs", ()):
            bell = getattr(self.plugin, "bell", None)
            if bell is not None:
                bell()

    def _refresh_station_menus(self):
        if not self.engine or not self.plugin.ready:
            return
        menus = {}
        for session in self.engine.sessions():
            if session.get("hidden"):
                continue
            sid = session["id"]
            status = session["status"]
            for call in session.get("players", []) + session.get("invited", []):
                if call in (self.plugin.call, "*") or not call:
                    continue
                items = menus.setdefault(call, [])
                if len(items) >= 10:
                    continue
                if status == "invited" and self.plugin.call != session.get("coordinator") and self.plugin.call in session.get("players", []):
                    items.append({"id": "accept:" + sid, "label": "Accept " + session["game"][:37]})
                elif status in ("active", "observing"):
                    items.append({"id": "sync:" + sid, "label": "Sync " + session["game"][:39]})
        menus = {call: items for call, items in menus.items() if items}
        # Do not exceed Ragtime's per-callsign menu limit (32 stations).
        for call in list(menus)[:32]:
            if menus[call] != self._station_menus.get(call):
                self.plugin.set_menu_for(call, menus[call])
        for call in self._station_menus.keys() - menus.keys():
            self.plugin.set_menu_for(call, [])
        self._station_menus = dict(list(menus.items())[:32])

    def _transport(self, state):
        self.transport.transport_changed(state)
        if self.tabs.available():
            self.plugin.call_soon(self.tabs.changed)

    def _station(self, call, locator):
        if self.engine and self.engine.callsign == call:
            self.tabs.changed()
            return
        self._close_engine()
        self._station_menus.clear()
        self._create_engine()
        self.tabs.station_changed()

    def _session(self, state, partner, params):
        self.transport._drain()

    def _notice_opened(self, message):
        """Navigate from Ragtime's notice link to its existing game table.

        No game state is changed and no RF is transmitted. An unknown,
        unrelated, or malformed record opens the lobby instead.
        """
        sid = notice_session_id(message, self.engine)
        if sid is not None and self.tabs.show_game(sid):
            return
        self.raise_window()

    def _menu(self, item, call, source):
        self.plugin.operator_active()
        if item == "open":
            self.raise_window()
        elif item == "web":
            self.open_web_window()
        elif item == "geo":
            self.geo_challenge.open()
        elif item == "ragchew" and call:
            self.plugin.request_call(call, "for a Radio Arcade game")
        elif item.startswith(("game:", "accept:", "sync:")) and call and self.engine:
            try:
                if item.startswith("game:"):
                    sid = self.engine.create_game(item.split(":", 1)[1], peer=call)
                else:
                    sid = item.split(":", 1)[1]
                    row = self.engine.session(sid)
                    if call not in row.get("players", []) + row.get("invited", []):
                        return
                    if item.startswith("accept:"):
                        self.engine.accept_invite(sid)
                    else:
                        self.engine.request_sync(sid)
                if not self.tabs.show_game(sid):
                    self.raise_full_window(sid)
            except (ValueError, KeyError, OSError) as exc:
                self.plugin.log("Radio Arcade menu action failed", call, exc)

    def _open_qt(self):
        if self.qt_app is None or not self.engine:
            return False
        try:
            from .desktop import ArcadeWindow
            from PySide6.QtCore import QObject, QEvent
            from PySide6.QtWidgets import QWidget

            self.window = ArcadeWindow(self.controller.settings, embedded_engine=self.engine)
            self.window.setWindowTitle("Radio Arcade · %s · Ragtime" % self.plugin.call)
            # The mock bench places its four windows in a 2x2 layout. This is
            # opt-in; normal Ragtime plugins keep their usual window size.
            if os.environ.get("RAGTIME_ARCADE_MOCK_LAYOUT") == "1":
                screen = self.qt_app.primaryScreen().availableGeometry()
                slot = 1 if self.data_dir.parent.name.startswith("b.conf") else 0
                half_width = screen.width() // 2
                half_height = screen.height() // 2
                self.window.setGeometry(screen.x() + slot * half_width + 10,
                                        screen.y() + half_height + 10,
                                        max(360, half_width - 20),
                                        max(400, half_height - 45))
            self.window.transport_label.setText("RAGTIME · RADIO GAMES")
            self.window.ragtime_managed_tx = True
            self.window.tx_toggle.setToolTip("Use Ragtime's transmission and safety controls")
            self.window.connect_service()
            self.window._apply_workspace_visibility()

            bridge = self
            class ActivityFilter(QObject):
                def __init__(self, window):
                    super().__init__(window)
                    self.window = window
                    self.last = -100.0

                def eventFilter(self, obj, event):
                    if (event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress)
                            and isinstance(obj, QWidget)
                            and (obj is self.window or self.window.isAncestorOf(obj))):
                        now = time.monotonic()
                        if now - self.last >= 30.0:
                            self.last = now
                            bridge.plugin.operator_active()
                    return False

            self._activity_filter = ActivityFilter(self.window)
            self.qt_app.installEventFilter(self._activity_filter)
            self.window.destroyed.connect(lambda: setattr(self, "window", None))
        except Exception as exc:
            self.plugin.log("Qt Radio Arcade window unavailable:", exc)
            self.window = None
            return False
        return True

    def raise_window(self):
        if self.tabs.show_lobby():
            self.plugin.operator_active()
            return
        self.raise_full_window()

    def open_web_window(self, sid=None):
        """Open the existing localhost web client sharing this Ragtime engine.

        No extra server or radio instance is created. A game deeplink is
        accepted only if it is a session already known to this station.
        """
        if self.server is None or not self.enable_web:
            self.plugin.log("Radio Arcade web interface is not available")
            return False
        url = "http://127.0.0.1:%d/" % self.server.server_port
        if sid is not None:
            try:
                if not self.engine:
                    return False
                self.engine.session(sid)
            except (ValueError, KeyError):
                self.plugin.log("Radio Arcade web: unknown game", sid)
                return False
            from urllib.parse import urlencode
            url += "?" + urlencode({"session": sid})
        self.plugin.operator_active()
        return bool(webbrowser.open(url))

    def raise_full_window(self, sid=None):
        self.plugin.operator_active()
        # The bundled, self-contained companion shows the existing Ragtime
        # localhost web UI. It does not open a second radio/game engine.
        # Prefer it over importing Qt into Ragtime's plugin Python runtime.
        # A missing or broken bundle falls back to embedded Qt, then browser.
        if self.server is not None:
            from .companion_launcher import launch_companion, installed_plugin_root
            from urllib.parse import urlencode
            url = 'http://127.0.0.1:%d/' % self.server.server_port
            if sid is not None and self.engine:
                try:
                    self.engine.session(sid)
                except (KeyError, ValueError):
                    sid = None
                if sid:
                    url += '?' + urlencode({'session': sid})
            try:
                plugin_root = installed_plugin_root(__file__)
                if launch_companion(plugin_root, url):
                    self.plugin.log('Radio Arcade: opened bundled full game window')
                    return
            except (OSError, ValueError, RuntimeError) as exc:
                self.plugin.log('Radio Arcade bundled window unavailable:', exc)
        # Legacy full Qt experience for users with PySide6 installed.
        if self.qt_app is not None and (self.window is not None or self._open_qt()):
            if sid and self.engine:
                try:
                    self.engine.session(sid)
                except (KeyError, ValueError):
                    pass
                else:
                    self.window._created_game(sid)
                    self.window._refresh_sessions()
            self.window.show()
            self.window.raise_()
            self.window.activateWindow()
        elif self.server is not None:
            webbrowser.open("http://127.0.0.1:%s/" % self.server.server_port)
        else:
            self.plugin.log("No Radio Arcade window is available.")

    def attach_qt(self, app):
        """Run Ragtime's plugin pump from Qt's main loop (not a worker)."""
        from PySide6.QtCore import QTimer
        self.qt_app = app
        app.setQuitOnLastWindowClosed(False)
        self._timer = QTimer()
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    def _poll(self):
        if not self.plugin.poll():
            self.qt_app.quit()

    def _legacy_live_frame(self, frame, ref):
        if self.engine is not None:
            self.engine.receive_frame(frame, ref=ref)

    def _close_engine(self):
        if self.legacy_listener is not None:
            self.legacy_listener.close()
            self.legacy_listener = None
        if getattr(self, "_activity_filter", None) is not None and self.qt_app is not None:
            self.qt_app.removeEventFilter(self._activity_filter)
            self._activity_filter = None
        if self.window is not None:
            self.window.close()
            self.window = None
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
            self.server_thread.join(timeout=2)
            self.server_thread = None
        if self.controller:
            self.controller.close()
            self.controller = None
        elif self.engine:
            self.engine.close()
        self.engine = None
        self.transport.on_overheard = None
        if self.spectators:
            self.spectators.close()
            self.spectators = None
        self._watch_card_state.clear()
        with self._turn_notice_lock:
            self._turn_notice_state.clear()
        self.transport.close()

    def shutdown(self):
        self.geo_challenge.stop()
        self.world_globus.disable()
        self._close_engine()
        if self.qt_app:
            self.qt_app.quit()
