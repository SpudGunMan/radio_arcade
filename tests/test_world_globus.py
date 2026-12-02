"""PR #250 proposed Globus SDK: contract tests without requiring its code."""
from __future__ import annotations

from types import SimpleNamespace
from unittest import TestCase

from radio_arcade.games.world_conquest import WorldConquestGame
from radio_arcade.games.world_geo import TERRITORIES, region_polygon_parts
from radio_arcade.world_globus import (
    WorldGlobus, REGIONS_LAYER, ARMIES_LAYER, FOCUS_LAYER,
    POINT_BUDGET, globus_regions, make_world_layers, _region_id,
)


class ProposedGlobus:
    has_globus = True

    def __init__(self):
        self.layers = {}
        self.log_messages = []
        self.click = None
        self.total_draws = 0
        self.total_removes = 0

    def on_globus_click(self, callback):
        self.click = callback

    def globus_layer(self, layer, title, marks, visible=True, clicks=False):
        self.total_draws += 1
        self.layers[layer] = {"title": title, "marks": list(marks), "clicks": clicks}

    def globus_remove(self, layer):
        self.total_removes += 1
        self.layers.pop(layer, None)

    def log(self, *args):
        self.log_messages.append(args)


class WorldGlobusTests(TestCase):
    def setUp(self):
        self.game = WorldConquestGame()
        self.players = ("AG7SU", "K7ABC")
        self.state = self.game.new_state(self.players)
        self.sid = "0123456789ABCDEF"
        self.row = {"id": self.sid, "game_id": 17, "revision": 0, "status": "active",
                    "view": self.game.view_model(self.state, self.players)}
        self.plugin = ProposedGlobus()
        self.transmissions = []
        self.picked = []
        self.plan = {"key": (self.sid, 0), "selected": None,
                     "source": None, "target": None, "alloc": {}}
        self.tabs = SimpleNamespace(world_plan={"game:" + self.sid: self.plan},
                                    select_world_region=lambda tab, i: self.picked.append((tab, i)))
        self.engine = SimpleNamespace(session=lambda sid: self.row if sid == self.sid else None,
                                      legal_action=lambda *args: self.transmissions.append(args))
        self.bridge = SimpleNamespace(tabs=self.tabs, engine=self.engine)
        self.globe = WorldGlobus(self.plugin, self.bridge)

    def test_geometry_budget_and_territory_coverage(self):
        regions, badges = make_world_layers(self.row)
        self.assertEqual(len(globus_regions()), 42)
        self.assertEqual(len(regions), sum(map(len, region_polygon_parts())))
        self.assertEqual(len(badges), 42)
        self.assertLessEqual(len(regions) + len(badges) + 5, 500)
        self.assertLessEqual(sum(len(m["points"]) for m in regions) + len(badges) + 5, 2000)
        self.assertLessEqual(sum(len(m["points"]) for m in regions) + len(badges), POINT_BUDGET)
        self.assertEqual({int(m["id"].split(":")[2]) for m in regions}, set(range(42)))
        self.assertEqual({m["id"] for m in regions + badges}.__len__(), len(regions + badges))
        for mark in regions:
            self.assertTrue(3 <= len(mark["points"]) <= 64)
            self.assertLessEqual(len(mark["tip"]), 80)
            self.assertEqual(mark["kind"], "area")
            self.assertIsNotNone(mark.get("fill"))
        for mark in badges:
            self.assertEqual(mark["kind"], "point")
            self.assertLessEqual(len(mark["label"]), 32)
        self.assertEqual(len(TERRITORIES), 42)

    def test_opt_in_clicks_update_local_selection_not_radio(self):
        self.assertTrue(self.globe.available())
        self.assertIsNotNone(self.plugin.click)
        self.assertTrue(self.globe.toggle(self.sid))
        self.assertEqual(set(self.plugin.layers), {REGIONS_LAYER, ARMIES_LAYER, FOCUS_LAYER})
        self.assertTrue(self.plugin.layers[REGIONS_LAYER]["clicks"])
        self.assertTrue(self.plugin.layers[ARMIES_LAYER]["clicks"])
        draws = self.plugin.total_draws
        # An out-of-context click cannot select our territories.
        self.plugin.click({"mark": {"layer": "other-plugin", "id": "wc:r:7:0"}})
        self.plugin.click({"mark": {"layer": REGIONS_LAYER, "id": "wc:r:99:0"}})
        self.plugin.click({"lat": 44.0, "lon": -122.0})
        self.assertEqual(self.picked, [])
        self.plugin.click(SimpleNamespace(mark={"layer": REGIONS_LAYER, "id": "wc:r:7:0"}))
        self.assertEqual(self.picked, [("game:" + self.sid, 7)])
        self.assertEqual(self.transmissions, [])
        self.assertEqual(self.plugin.total_draws, draws)  # unchanged plan; no redundant repaints
        self.plan["selected"] = 7
        self.globe.refresh_focus()
        focus = self.plugin.layers[FOCUS_LAYER]["marks"]
        self.assertEqual(len(focus), 1)
        self.assertEqual(focus[0]["id"], "wc:f:7")
        # Clicking the army label should pick the same territory.
        self.plugin.click({"mark": {"layer": ARMIES_LAYER, "id": "wc:a:7"}})
        self.assertEqual(self.picked[-1], ("game:" + self.sid, 7))
        self.assertEqual(self.transmissions, [])
        self.assertTrue(self.globe.toggle(self.sid))
        self.assertFalse(self.globe.enabled_for(self.sid))
        self.assertFalse(self.plugin.layers)

    def test_session_commit_refreshes_regions_but_does_not_transmit(self):
        self.globe.toggle(self.sid)
        draws = self.plugin.total_draws
        self.globe.changed(self.sid)
        self.assertEqual(self.plugin.total_draws, draws)
        self.row["revision"] = 1
        self.state["armies"][0] += 2
        self.row["view"] = self.game.view_model(self.state, self.players)
        self.globe.changed(self.sid)
        self.assertGreaterEqual(self.plugin.total_draws, draws + 2)
        first = next(m for m in self.plugin.layers[ARMIES_LAYER]["marks"] if m["id"] == "wc:a:0")
        self.assertEqual(first["label"], str(self.state["armies"][0]))
        self.assertEqual(self.transmissions, [])

    def test_attack_plan_highlights_route_with_unique_marks(self):
        self.globe.toggle(self.sid)
        self.plan.update(selected=0, source=0, target=29)
        self.globe.refresh_focus()
        marks = self.plugin.layers[FOCUS_LAYER]["marks"]
        self.assertEqual([m["kind"] for m in marks], ["point", "point", "path"])
        self.assertEqual(len({m["id"] for m in marks}), len(marks))
        self.assertEqual(self.transmissions, [])

    def test_missing_sdk_or_capability_keeps_original_ui(self):
        old = SimpleNamespace(log=lambda *a: None)
        unavailable = WorldGlobus(old, self.bridge)
        self.assertFalse(unavailable.available())
        self.assertFalse(unavailable.toggle(self.sid))
        self.assertIsNone(unavailable.session_id)
        plugin = ProposedGlobus()
        plugin.has_globus = False
        self.assertFalse(WorldGlobus(plugin, self.bridge).available())
        self.assertIsNone(_region_id({"layer": "other-plugin", "id": "wc:r:0:0"}))
        # Real 1.8.0 SDK notification uses a tuple, not a mark dict.
        self.assertEqual(_region_id((REGIONS_LAYER, "wc:r:7:0")), 7)
        self.assertEqual(_region_id((ARMIES_LAYER, "wc:a:7")), 7)
        self.assertIsNone(_region_id(("other-plugin", "wc:r:7:0")))
        self.assertIsNone(_region_id((REGIONS_LAYER, "wc:r:999:0")))
