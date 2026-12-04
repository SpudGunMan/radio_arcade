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
        self._menu_registered = False
        self._menu_key = None
        # Register only if the new SDK provides the callback. Old Ragtime
        # installs receive no unknown requests or background work.
        self.bind()

    def bind(self):
        """Register once, including after a delayed hello/capability handshake."""
        if not self.available():
            return
        if not self._registered:
            self.plugin.on_globus_click(self.clicked)
            self._registered = True
        if not self._menu_registered and callable(getattr(self.plugin, "on_globus_menu", None)):
            self.plugin.on_globus_menu(self.menu_selected)
            self._menu_registered = True

    def available(self):
        methods = ("globus_layer", "globus_remove", "on_globus_click")
        if not all(callable(getattr(self.plugin, name, None)) for name in methods):
            return False
        # The Python SDK exposes helpers even against old hosts. Only the
        # *hello* capability proves that the running Ragtime supports Globus.
        return getattr(self.plugin, "has_globus", False) is True

    @staticmethod
    def _menu_for(row, local_call):
        """Small, phase-aware right-click actions (max 12 items per plugin)."""
        view = row.get("view") or {}
        items = [{"id": "wc:open", "label": "Open World Conquest controls"}]
        if (row.get("status") != "active" or row.get("current_player") != local_call
                or row.get("pending_action") or row.get("resync_pending")
                or view.get("finished")):
            return items
        phase = view.get("phase")
        items.append({"id": "wc:select", "label": "Select this territory"})
        if phase == "reinforce":
            items.extend((
                {"id": "wc:add-one", "label": "Stage +1 army here (local)"},
                {"id": "wc:add-rest", "label": "Stage remaining armies here (local)"},
                {"id": "wc:commit", "label": "Commit planned reinforcements 📡"},
                {"id": "wc:clear", "label": "Clear planned reinforcements"},
            ))
            if view.get("rules") == "classic" and view.get("card_sets"):
                items.append({"id": "wc:trade", "label": "Trade three Risk cards 📡"})
        elif phase == "attack":
            items.extend((
                {"id": "wc:source", "label": "Set this as attack source"},
                {"id": "wc:target", "label": "Target this territory"},
                {"id": "wc:attack", "label": "Roll one battle round 📡"},
                {"id": "wc:attack-all", "label": "Fight all battle rounds 📡"},
                {"id": "wc:attack-end", "label": "Finish attacks 📡"},
            ))
        elif phase == "fortify":
            items.extend((
                {"id": "wc:source", "label": "Move armies FROM here"},
                {"id": "wc:target", "label": "Move armies TO here"},
                {"id": "wc:move-one", "label": "Move one army 📡"},
                {"id": "wc:move-max", "label": "Move maximum armies 📡"},
                {"id": "wc:turn-end", "label": "End turn 📡"},
            ))
        return items

    def _update_menu(self, row):
        setter = getattr(self.plugin, "set_globus_menu", None)
        if not callable(setter) or not self._menu_registered:
            return
        items = self._menu_for(row, getattr(self.plugin, "call", None))
        # Update only when an action becomes possible/forbidden; never spam
        # the host once per painted frame or every cursor movement.
        key = tuple((i["id"], i["label"]) for i in items)
        if key != self._menu_key:
            setter(items)
            self._menu_key = key

    def menu_selected(self, item, click):
        """Dispatch a Globus context action via the *same native game code*.

        Right-click supplies an exact known territory mark, not arbitrary
        coordinates to convert into a speculative region. Staging doesn't TX;
        only explicit actions with a radio symbol can commit a move.
        """
        if not self.session_id or not isinstance(item, str) or not item.startswith("wc:"):
            return
        try:
            row = self.bridge.engine.session(self.session_id)
            if row.get("game_id") != 17 or row.get("hidden") or row.get("archived"):
                return
            tab = "game:" + self.session_id
            if item == "wc:open":
                self.bridge.tabs.show_game(self.session_id)
                return
            permitted = {i["id"] for i in self._menu_for(row, getattr(self.plugin, "call", None))}
            if item not in permitted or not self.bridge.tabs or tab in getattr(self.bridge.tabs, "replays", {}):
                return
            mark = click.get("mark") if isinstance(click, dict) else getattr(click, "mark", None)
            region = _region_id(mark)
            if item in ("wc:select", "wc:source", "wc:target", "wc:add-one", "wc:add-rest"):
                if region is None:
                    return  # Menu opened on empty globe, station, or other layer.
                role = "selected" if item in ("wc:select", "wc:add-one", "wc:add-rest") else item[3:]
                if not self.bridge.tabs.stage_world_region(tab, region, role):
                    return
                if item in ("wc:select", "wc:source", "wc:target"):
                    return
            # Keep the staged plan bound to the *confirmed* revision even
            # if a menu action happens before a native paint callback.
            current_key = (row["id"], row.get("revision"))
            staged = self.bridge.tabs.world_plan.get(tab)
            if not staged or staged.get("key") != current_key:
                self.bridge.tabs.world_plan[tab] = {"key": current_key,
                    "selected": None, "source": None, "target": None, "alloc": {}}
            # Reuse exactly the same guards and RF action path as native
            # buttons. No new world state or wire message format.
            hit = {"sid": self.session_id, "revision": row.get("revision"),
                   "kind": "world-conquest"}
            action = item[3:]
            if action != "select":
                self.bridge.tabs._world_action(tab, hit, row, action)
        except (KeyError, ValueError, RuntimeError, OSError, TypeError) as exc:
            self.plugin.log("World Conquest Globus menu:", exc)

    def enabled_for(self, sid):
        return self.session_id == sid

    def blocked_by_geography(self):
        """Only one interactive Globus game may own the globe at once."""
        geo = getattr(self.bridge, "geo_challenge", None)
        game = getattr(geo, "game", None)
        return bool(getattr(geo, "live_code", None)) or (game is not None and game.phase in ("question", "feedback"))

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
        if self._menu_key is not None and callable(getattr(self.plugin, "set_globus_menu", None)):
            try:
                self.plugin.set_globus_menu([])
            except (OSError, RuntimeError, ValueError) as exc:
                self.plugin.log("World Conquest Globus menu cleanup:", exc)
        self._menu_key = None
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
            self._update_menu(row)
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
