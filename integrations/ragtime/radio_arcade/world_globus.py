"""Optional, local-only World Conquest overlay for Ragtime's proposed Globus API.

Ragtime PR #250 is currently documentation only. No SDK functions are called
until a running Ragtime implements them. This module never sends App/RF data;
all real moves continue through the normal ArcadeService / native-tab controls.
"""
from __future__ import annotations

from functools import lru_cache
from math import floor

from .games.world_geo import TERRITORIES, region_polygon_parts

REGIONS_LAYER = "arcade-world-regions"
ARMIES_LAYER = "arcade-world-armies"
FOCUS_LAYER = "arcade-world-selection"
LAYERS = (REGIONS_LAYER, ARMIES_LAYER, FOCUS_LAYER)
OWNERS = ("#168d79", "#b68039", "#8867c0", "#bf6673", "#3f90bb", "#baa151", "#45596b")
POINT_BUDGET = 1800  # Globus: <= 2,000 total places per plugin, allow focus paths.


def _dist2(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    denom = dx * dx + dy * dy
    if not denom:
        return (p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2
    t = max(0., min(1., ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / denom))
    return (p[0] - a[0] - t * dx) ** 2 + (p[1] - a[1] - t * dy) ** 2


def _rdp(points, epsilon):
    if len(points) < 3:
        return list(points)
    a, b = points[0], points[-1]
    biggest, pivot = 0., -1
    for i in range(1, len(points) - 1):
        d = _dist2(points[i], a, b)
        if d > biggest:
            biggest, pivot = d, i
    if pivot < 0 or biggest <= epsilon ** 2:
        return [a, b]
    return _rdp(points[:pivot + 1], epsilon)[:-1] + _rdp(points[pivot:], epsilon)


def _ring(raw, tolerance):
    points = list(raw[:-1] if raw[0] == raw[-1] else raw)
    if len(points) < 4:
        return points
    # Simplify a *closed* ring as two open chains separated at the point
    # farthest from the first vertex. Never erase an island or territory.
    pivot = max(range(1, len(points)), key=lambda i: _dist2(points[i], points[0], points[0]))
    reduced = _rdp(points[:pivot + 1], tolerance)[:-1] + _rdp(points[pivot:] + [points[0]], tolerance)[:-1]
    if len(reduced) < 3:
        reduced = [points[floor(i * len(points) / 3)] for i in range(3)]
    if len(reduced) > 64:
        reduced = [reduced[floor(i * len(reduced) / 64)] for i in range(64)]
    return reduced


@lru_cache(maxsize=1)
def globus_regions():
    """Precompute simplified, topology-preserving-by-part coastline marks.

    Each island remains an independent area, all 42 territory IDs remain
    stable, and the total fits 500 marks / 2,000 places with a focus reserve.
    No raw geometry or simplified geometry is ever transmitted over radio.
    """
    parts = region_polygon_parts()
    for tolerance in (0.2, 0.4, 0.7, 1.0, 1.5, 2.0, 2.8, 3.8, 5.0, 8., 12., 20., 40., 80.):
        rings = tuple(tuple(tuple(_ring(ring, tolerance)) for ring in part) for part in parts)
        n_points = sum(len(r) for group in rings for r in group) + len(TERRITORIES)
        if n_points <= POINT_BUDGET:
            return rings
    raise AssertionError("World Conquest geography exceeds Globus budget")


def _point(lon, lat):
    return {"lat": round(float(lat), 4), "lon": round(float(lon), 4)}


def make_world_layers(row):
    """Return overlay marks for the locally-known, authoritative game state."""
    view = row.get("view") or {}
    if view.get("kind") != "world-conquest" or len(view.get("regions", ())) != len(TERRITORIES):
        raise ValueError("World Conquest game has no displayable state")
    regions, badges = [], []
    for reg, parts in zip(view["regions"], globus_regions()):
        i = int(reg["id"])
        owner = int(reg["owner"])
        name = reg["name"]
        station = "Neutral" if owner == 6 else view["scores"][owner]["name"]
        armies = int(reg["armies"])
        tip = f"{name} · {station} · {armies} armies"[:80]
        colour = OWNERS[owner]
        for part_index, ring in enumerate(parts):
            if len(ring) < 3:
                continue
            regions.append({"id": f"wc:r:{i}:{part_index}", "kind": "area",
                            "points": [_point(lon, lat) for lon, lat in ring],
                            "colour": colour, "fill": colour, "width": 1.5, "tip": tip})
        badges.append({"id": f"wc:a:{i}", "kind": "point",
                       "at": _point(reg["lon"], reg["lat"]),
                       "size": 5, "label": str(armies), "colour": "#f8e9bb", "tip": tip})
    return regions, badges


def _region_id(mark):
    # SDK 1.8.0's GlobusClick.mark is a (layer, id) tuple. The wire
    # notification and our older simulations use {layer, id} objects.
    if isinstance(mark, (tuple, list)) and len(mark) == 2:
        mark = {"layer": mark[0], "id": mark[1]}
    elif not isinstance(mark, dict):
        mark = {"layer": getattr(mark, "layer", None), "id": getattr(mark, "id", None)}
    if mark.get("layer") not in LAYERS:
        return None
    raw = str(mark.get("id", ""))
    pieces = raw.split(":")
    if len(pieces) not in (3, 4) or pieces[0] != "wc" or pieces[1] not in ("r", "a", "f"):
        return None
    if pieces[1] == "r" and len(pieces) != 4:
        return None
    if pieces[1] != "r" and len(pieces) != 3:
        return None
    try:
        i = int(pieces[2])
    except ValueError:
        return None
    return i if 0 <= i < len(TERRITORIES) else None


class WorldGlobus:
    """One opt-in board at a time. Globus is a second *view*, never a game."""

    def __init__(self, plugin, bridge):
        self.plugin = plugin
        self.bridge = bridge
        self.session_id = None
        self.revision = None
        self._focus_key = None
        self._registered = False
        # Register only if the new SDK provides the callback. Old Ragtime
        # installs receive no unknown requests or background work.
        self.bind()

    def bind(self):
        """Register once, including after a delayed hello/capability handshake."""
        if not self._registered and self.available():
            self.plugin.on_globus_click(self.clicked)
            self._registered = True

    def available(self):
        methods = ("globus_layer", "globus_remove", "on_globus_click")
        if not all(callable(getattr(self.plugin, name, None)) for name in methods):
            return False
        # The Python SDK exposes helpers even against old hosts. Only the
        # *hello* capability proves that the running Ragtime supports Globus.
        return getattr(self.plugin, "has_globus", False) is True

    def enabled_for(self, sid):
        return self.session_id == sid

    def blocked_by_geography(self):
        """Only one interactive Globus game may own the globe at once."""
        game = getattr(getattr(self.bridge, "geo_challenge", None), "game", None)
        return game is not None and game.phase in ("question", "feedback")

    def toggle(self, sid):
        if self.session_id == sid:
            self.disable()
            return True
        if not self.available() or not self.bridge.engine:
            return False
        # Clicks are sent to every listening plugin handler. Do not let a
        # World Conquest overlay consume a click intended as a solo answer.
        if self.blocked_by_geography():
            return False
        try:
            self.bind()
            row = self.bridge.engine.session(sid)
            if (row.get("game_id") != 17 or not row.get("view", {}).get("regions")
                    or row.get("hidden") or row.get("archived")):
                return False
            self.disable()
            self.session_id = sid
            self.changed(sid, force=True)
            return True
        except (KeyError, ValueError, RuntimeError, OSError, TypeError) as exc:
            self.plugin.log("World Conquest Globus unavailable:", exc)
            self.disable()
            return False

    def disable(self):
        self.session_id = None
        self.revision = None
        self._focus_key = None
        if self.available():
            for layer in LAYERS:
                try:
                    self.plugin.globus_remove(layer)
                except (OSError, RuntimeError, ValueError) as exc:
                    self.plugin.log("World Conquest Globus cleanup:", exc)

    def changed(self, sid=None, *, force=False):
        if not self.session_id or (sid is not None and self.session_id != sid):
            return
        try:
            row = self.bridge.engine.session(self.session_id)
            if row["game_id"] != 17 or row.get("hidden") or row.get("archived"):
                self.disable()
                return
            if force or self.revision != row.get("revision"):
                regions, armies = make_world_layers(row)
                self.plugin.globus_layer(REGIONS_LAYER, "World Conquest territories", regions, clicks=True)
                self.plugin.globus_layer(ARMIES_LAYER, "World Conquest armies", armies, clicks=True)
                self.revision = row.get("revision")
                self._focus_key = None
            self.refresh_focus(row)
        except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
            self.plugin.log("World Conquest Globus update failed:", exc)
            self.disable()

    def refresh_focus(self, row=None):
        if not self.session_id:
            return
        row = row or self.bridge.engine.session(self.session_id)
        tab = "game:" + self.session_id
        plan = self.bridge.tabs.world_plan.get(tab) or {}
        if plan.get("key") != (row["id"], row.get("revision")):
            plan = {}  # Committed move invalidates the old local plan.
        # Planning is entirely local. Add one subtle marker for the currently
        # selected territory and a great-circle line for a staged attack.
        indexes = tuple(plan.get(key) for key in ("selected", "source", "target"))
        if indexes == self._focus_key:
            return
        regions = row.get("view", {}).get("regions") or ()
        marks = []
        seen = set()
        for index, colour in zip(indexes, ("#fff4c3", "#00f5c4", "#fbbf24")):
            if isinstance(index, int) and 0 <= index < len(regions) and index not in seen:
                seen.add(index)
                reg = regions[index]
                marks.append({"id": f"wc:f:{index}", "kind": "point",
                              "at": _point(reg["lon"], reg["lat"]),
                              "size": 9, "colour": colour,
                              "tip": f"Selected: {reg['name']}"[:80]})
        a, b = indexes[1:]
        if isinstance(a, int) and isinstance(b, int) and a != b and 0 <= a < len(regions) and 0 <= b < len(regions):
            ra, rb = regions[a], regions[b]
            marks.append({"id": "wc:route", "kind": "path",
                          "from": _point(ra["lon"], ra["lat"]),
                          "to": _point(rb["lon"], rb["lat"]),
                          "colour": "#fbbf24", "width": 3, "dash": True})
        self.plugin.globus_layer(FOCUS_LAYER, "World Conquest selection", marks)
        self._focus_key = indexes

    def clicked(self, click):
        if not self.session_id:
            return
        mark = click.get("mark") if isinstance(click, dict) else getattr(click, "mark", None)
        index = _region_id(mark)
        if index is None:
            return  # Other plugins, native station dots and empty globe.
        tab = "game:" + self.session_id
        self.bridge.tabs.select_world_region(tab, index)
        self.refresh_focus()
