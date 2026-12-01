"""Ragtime App 1 transport for the Radio Arcade engine.

Ragtime owns the Data2G host, sessions, regulatory controls and airtime.  This
module only carries opaque Radio Arcade frames through Ragtime's plugin API.
No independent modem, rig, KISS socket or PTT access is opened.
"""
from __future__ import annotations

from collections import deque
from hashlib import blake2s
import math
import os
from pathlib import Path
import struct
import threading
import time
import webbrowser

from .service import ArcadeService, station_name
from .settings import Settings
from .store import SessionStore
from .wire import Packet, decode

APP_ID = 1
# Invalid as a v6 compact frame: its second byte is always <= 15.
FRAGMENT_MAGIC = b"\x00\xf1\x01"
_FRAGMENT = struct.Struct("!3s8sBBH")
MAX_FRAME = 240
MAX_PENDING = 64
ASSEMBLY_TTL = 180.0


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
    supports_hands = False     # Ragtime owns D2G Hand windows
    cwid_active = True         # Ragtime/host already identifies each D2G burst
    cwid_warning = None

    def __init__(self, plugin):
        self.plugin = plugin
        self.on_frame = lambda frame: None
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
            self._notice = self._invitation_notice(self._active)
            self._parts = fragment(self._active, self.plugin.room(self._path, self._notice))
            self._part_index = 0
            self._trace("drain", getattr(decode(self._active), "kind", "?"), "parts", len(self._parts), "path", self._path, "room", self.plugin.room(self._path))
            self._send_part()
        except Exception as exc:
            self.plugin.log("Radio Arcade send preparation failed:", exc)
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
            self.plugin.send(part, path=self._path, to=self._to, start=start,
                             notice=self._notice if self._part_index == 0 else None,
                             on_state=lambda out: self._sent_part(token, out))
        except Exception as exc:
            self.plugin.log("Radio Arcade Ragtime send refused:", exc)
            self._finish()

    def _sent_part(self, token, outgoing):
        self._trace("send-state", outgoing.id, outgoing.state, "reason", outgoing.reason, "why", outgoing.why, "held", outgoing.held, "active", bool(self._active))
        if token is not self._part_token or self._active is None:
            return  # stale delivered/sealed notification for an earlier send
        if outgoing.state == "rejected" or outgoing.lost:
            self.plugin.log("Radio Arcade send rejected:", outgoing.reason,
                            "retry:", outgoing.retry)
            self._finish()
        elif outgoing.gone:
            self._part_index += 1
            if self._part_index < len(self._parts):
                self._send_part()
            else:
                self._finish()

    def _finish(self):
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
            packet = decode(frame)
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
        with self._lock:
            self._stopped = True
            self._waiting.clear()
            self._known.clear()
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
        record = decode(frame)
    except ValueError:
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
        self.transport = RagtimeTransport(plugin)
        self.engine = None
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
        self._station_menus = {}
        from .ragtime_tabs import NativeArcadeTabs
        self.tabs = NativeArcadeTabs(plugin, self)
        plugin.on_ready(self._ready)
        plugin.on_message(lambda message: self.transport.received(message))
        plugin.on_transport(self._transport)
        plugin.on_station(self._station)
        plugin.on_menu(self._menu)
        plugin.on_window_raise(self.raise_window)
        if hasattr(plugin, "on_notice_opened"):  # Ragtime Python SDK 1.4+
            plugin.on_notice_opened(self._notice_opened)
        plugin.on_session(self._session)
        plugin.on_limits(lambda limits: self.transport._drain())
        plugin.on_shutdown(self.shutdown)

    def _ready(self):
        self._create_engine()
        games = []
        if self.engine:
            games = [{"id": "game:" + info.key, "label": info.name}
                     for info in self.engine.catalog()
                     if info.max_players >= 2 and info.clients]
        self.plugin.set_menu([
            {"id": "open", "label": "Open Radio Arcade"},
            {"id": "invite", "label": "Invite to a game", "needs": "any", "items": games},
            {"id": "ragchew", "label": "Ask for a ragchew", "needs": "broadcast"},
        ])
        self.tabs.ready()

    def _create_engine(self):
        if not self.plugin.call:
            self.plugin.log("Radio Arcade waits for a station callsign in Ragtime.")
            return
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.transport = RagtimeTransport(self.plugin)
        self.engine = ArcadeService(self.plugin.call, self.transport,
                    store=SessionStore(self.data_dir / ("arcade-" + self.plugin.call + ".db")))
        with self._turn_notice_lock:
            self._turn_notice_state = {
                row["id"]: (row.get("status"), row.get("current_player"), row.get("revision"))
                for row in self.engine.sessions()
            }
        self.engine.subscribe(self._engine_event)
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

    def _engine_event(self, event):
        if event.name not in ("invitation", "session_updated", "cq_request", "chat_message"):
            return
        if event.name in ("invitation", "session_updated"):
            self.plugin.call_soon(self._refresh_station_menus)
        self.plugin.call_soon(self.tabs.changed, event.session, event.name, event.data)
        if event.name == "session_updated":
            self.plugin.call_soon(
                self._turn_changed, event.session, event.data.get("session")
            )
            return
        if event.name == "invitation" and event.session:
            self.plugin.call_soon(self._remember_turn_state, event.session)
        def note():
            now = time.monotonic()
            if now - self._last_note < 2.1:
                return
            self._last_note = now
            if event.name == "invitation":
                sender = event.data.get("sender", "A station")
                title = event.data.get("game", "a game")
                self.plugin.note("%s invited you to %s; open Radio Arcade to play" % (sender, title),
                                 tab="broadcast", call=sender if sender != "A station" else None)
            elif event.name == "cq_request":
                sender = event.data.get("callsign")
                self.plugin.note("%s is looking for a game of %s" %
                                 (sender, event.data.get("game", "Radio Arcade")),
                                 tab="broadcast", call=sender)
            elif event.name == "chat_message":
                message = event.data.get("message", {})
                sender = message.get("sender")
                if not sender or sender == self.plugin.call:
                    return
                body = str(message.get("body", ""))
                body = " ".join(body.split())
                path = "session" if self.plugin.partner == sender else "broadcast"
                self.plugin.note(("%s (Radio Arcade): %s" % (sender, body))[:200],
                                 tab=path, call=sender)
        self.plugin.call_soon(note)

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
        """Add a Ragtime chat note only when a table transitions into our turn."""
        if not sid or not isinstance(row, dict):
            return
        sid = str(sid)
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
        self.plugin.note(
            ("Your turn in %s%s; open Radio Arcade to play" %
             (game, " with " + peer if peer else "")),
            tab=path,
            call=target,
        )
        # Ragtime's built-in bell is a local attention cue, not an App
        # message. Avoid an unnecessary beep when this exact game tab is
        # already open and its turn banner is visible.
        if "game:" + sid not in getattr(self.plugin, "open_tabs", ()):
            bell = getattr(self.plugin, "bell", None)
            if bell is not None:
                bell()

    def _refresh_station_menus(self):
        if not self.engine or not self.plugin.ready:
            return
        menus = {}
        for session in self.engine.sessions():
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

    def _station(self, call, locator):
        if self.engine and self.engine.callsign == call:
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
                    self.raise_full_window()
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
            self.window.tx_toggle.setEnabled(False)
            self.window.tx_toggle.setText("TX CONTROLLED BY RAGTIME")
            self.window.tx_toggle.setToolTip("Use Ragtime's transmission and safety controls")
            self.window.connect_service()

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

    def raise_full_window(self):
        self.plugin.operator_active()
        if self.qt_app is not None and (self.window is not None or self._open_qt()):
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

    def _close_engine(self):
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
        with self._turn_notice_lock:
            self._turn_notice_state.clear()
        self.transport.close()

    def shutdown(self):
        self._close_engine()
        if self.qt_app:
            self.qt_app.quit()
