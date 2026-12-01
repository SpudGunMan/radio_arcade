"""Passive Ragtime game discovery and opt-in spectator state.

Not a player transport. There is no method here that can key a radio:
the observer's transport rejects *all* send attempts, including sync.
"""
from __future__ import annotations

from collections import OrderedDict, deque
from threading import RLock
import time

from .service import ArcadeService
from .store import SessionStore
from .wire import Kind, Packet

MAX_SEEN = 48
MAX_FRAMES = 64
DISCOVERY_TTL = 2 * 60 * 60
STATE_KINDS = frozenset({
    Kind.START, Kind.SNAPSHOT, Kind.COMMIT, Kind.CHAT,
    Kind.HOST_ANNOUNCE, Kind.HOST_ROSTER, Kind.HOST_CHAT,
})


class PassiveTransport:
    """ArcadeService-compatible RX-only transport; never emits RF."""
    supports_compact = False
    cwid_active = False

    def __init__(self):
        self.on_frame = None

    def send(self, frame):
        raise PermissionError("spectator transport is physically receive-only")

    def close(self):
        pass


class SpectatorMonitor:
    def __init__(self, callsign, store_path, registry, on_change=None):
        self.call = callsign
        self.lock = RLock()
        self.transport = PassiveTransport()
        self.engine = ArcadeService(
            callsign, self.transport, store=SessionStore(store_path),
            registry=registry, observer_mode=True, tx_enabled=False,
            discovery_auto_reply=False,
        )
        self.entries = OrderedDict()
        self.on_change = on_change

    def close(self):
        self.engine.close()

    def candidates(self):
        with self.lock:
            return [dict(row, frames=None) for row in reversed(self.entries.values())]

    def candidate(self, sid):
        sid = str(sid).upper()
        with self.lock:
            row = self.entries.get(sid)
            return dict(row, frames=None) if row else None

    def watching(self, sid):
        with self.lock:
            return bool(self.entries.get(str(sid).upper(), {}).get("watching"))

    def receive(self, frame, packet, path):
        """Only validated, third-party *broadcast* App frames reach this gate."""
        if path != "broadcast" or not isinstance(packet, Packet) or packet.source == self.call:
            return
        sid = f"{packet.session:016X}"
        notify = False
        watched = False
        with self.lock:
            now = time.monotonic()
            for key, row in list(self.entries.items()):
                if not row["watching"] and now - row["updated"] > DISCOVERY_TTL:
                    del self.entries[key]
            row = self.entries.get(sid)
            if row is None and packet.kind in (Kind.INVITE, Kind.ACCEPT):
                # An overheard ACCEPT can be the first packet we receive.
                # Its sender is the invitee; its recipient is the inviter.
                if (packet.destination in (self.call, "*", packet.source)
                        or packet.payload):
                    return
                try:
                    game = self.engine.registry.by_id(packet.game)
                except ValueError:
                    return
                inviter = packet.source if packet.kind == Kind.INVITE else packet.destination
                invitee = packet.destination if packet.kind == Kind.INVITE else packet.source
                if self.call in (inviter, invitee):
                    return
                row = {
                    "id": sid, "game_id": packet.game, "game": game.name,
                    "inviter": inviter, "invitee": invitee,
                    "accepted": packet.kind == Kind.ACCEPT, "cancelled": False,
                    "watching": False, "updated": now,
                    "frames": deque(maxlen=MAX_FRAMES),
                }
                self.entries[sid] = row
                while len(self.entries) > MAX_SEEN:
                    self.entries.popitem(last=False)
                notify = True
            elif row is None or packet.game != row["game_id"]:
                return
            elif packet.kind == Kind.INVITE:
                # A retransmitted INVITE must not undo the ACCEPT.
                if packet.source != row["inviter"] or packet.destination != row["invitee"]:
                    return
            elif packet.kind == Kind.ACCEPT:
                if (packet.source == row["invitee"] and
                    packet.destination == row["inviter"] and
                    not packet.payload and not row["accepted"] and not row["cancelled"]):
                    row["accepted"] = True
                    notify = True
            elif packet.kind == Kind.CANCEL_INVITE:
                if (packet.source == row["inviter"] and
                    packet.destination == row["invitee"] and
                    not packet.payload and not row["accepted"] and not row["cancelled"]):
                    row["cancelled"] = True
                    notify = True
            elif packet.kind in STATE_KINDS:
                # Don't let a third station forge the authoritative game state.
                if packet.kind in (
                    Kind.START, Kind.SNAPSHOT, Kind.COMMIT,
                    Kind.HOST_ANNOUNCE, Kind.HOST_ROSTER, Kind.HOST_CHAT
                ) and packet.source != row["inviter"]:
                    return
                row["frames"].append(bytes(frame))
                watched = row["watching"]
            else:
                return
            row["updated"] = now
            self.entries.move_to_end(sid)
        if watched:
            # No network sends occur during reception, even on a bad state.
            self.engine.receive_frame(frame)
        if notify and self.on_change:
            self.on_change(sid)

    def watch(self, sid):
        """Operator's local choice. Never requests a snapshot or sends an ACK."""
        sid = str(sid).upper()
        with self.lock:
            row = self.entries.get(sid)
            if row is None or (row["cancelled"] and not row["watching"]):
                return False
            if row["watching"]:
                return True
            row["watching"] = True
            frames = tuple(row["frames"])
        for frame in frames:
            self.engine.receive_frame(frame)
        if self.on_change:
            self.on_change(sid)
        return True

    def session(self, sid):
        sid = str(sid).upper()
        with self.lock:
            row = self.entries.get(sid)
            if row is None or not row["watching"]:
                return None
            candidate = dict(row, frames=None)
        try:
            state = self.engine.session(sid)
            state["spectator"] = True
            state["game"] = candidate["game"]
            state["invitee"] = candidate["invitee"]
            state["accepted"] = candidate["accepted"]
            return state
        except (KeyError, ValueError):
            return {
                "id": sid, "game_id": candidate["game_id"],
                "game": candidate["game"], "coordinator": candidate["inviter"],
                "players": [candidate["inviter"], candidate["invitee"]],
                "invitee": candidate["invitee"], "accepted": candidate["accepted"],
                "status": "cancelled" if candidate["cancelled"] else "observing", "revision": 0,
                "view": None, "state": None, "current_player": None,
                "last_move": None, "spectator": True, "hosted": False,
            }
