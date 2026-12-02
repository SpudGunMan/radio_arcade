# World Conquest — coastlines and small-screen command desk

World Conquest is a 42-territory, Risk-inspired game (ID 17). The UX
refinement keeps the game and radio protocol backward-compatible. Stable
territory IDs, names, continent bonuses, adjacency, deterministic dice,
state codec (53 bytes for the initial state), and action bytes are unchanged.
No map geometry goes over RF.

## Map artwork

The data file radio_arcade/games/data/world_conquest_regions.geojson now holds
coastline-clipped MultiPolygon features, rather than one rough polygon per
region. The 42 primary pieces remain available through region_polygons();
the full 182 clickable coastal/island pieces are returned by
region_polygon_parts(). Native desktop, browser and Ragtime canvas render
all parts using the same stable region ID, including islands like Japan,
Greenland and Indonesia.

The art is a stylized game partition of land, *not geopolitical or legal
borders*. Shapes come from the public-domain Natural Earth ne_110m_land
data, partitioned with stable region centers and latitude-weighted Voronoi
cells. Small islands and very small slivers below 0.2 square degrees are
omitted for legibility. Visual detail is local static data only.

To rebuild: use tools/build_world_conquest_atlas.py with the argument
--land /path/to/ne_110m_land.shp and optional developer-time dependencies
shapely and pyshp. Natural Earth data: https://www.naturalearthdata.com/.
None of these dependencies is required to play.

## Interaction

- **Desktop Qt:** A compact two/three-column command desk is placed *before*
  the adaptive-height map. Main actions are first: Commit armies,
  Attack / End attacks, Fortify / End turn. Territory clicks and island
  pieces share the same hit target; the map auto-fits its window.
  Scroll to zoom (up to 5×); middle-drag to pan. Those actions are local.
- **Browser:** A narrow viewport places the command desk *above* the map.
  Reinforcement and battle actions appear before optional territory
  details. A details drawer keeps long border lists collapsed. The map
  has one keyboard-accessible group per territory, regardless of islands.
  Use the local +/− zoom controls (up to 4×), directional pan arrows,
  and Fit button to explore tightly packed territories on narrow screens.
- **Ragtime native plugin:** Commands are drawn in bounded rows directly
  below the native title, before the map. At very small tab heights the
  map compresses first and actions remain visible and clickable. When no
  usable map fits, Next Owned / Next From / Next Enemy / Next Ally buttons
  cycle through selectable territories without any transmission.
- **Terminal:** Select territories with keyboard-friendly menus. Reinforce,
  attack and fortify drafts are local until the explicit RF action. A
  plain-text game view works without requiring a vector map.

Clicking the already selected territory (or its army marker) deselects it.
Staged reinforcement assignments stay intact; removing an attack/fortify
source also clears the now-invalid destination.

Selecting a region, assigning reinforcement totals, setting a source/target
and choosing dice do *not* transmit. Only final game actions enter the
existing Radio Arcade move/RF queue. An arrow ↗ marks these operations.

## Checks

tests/test_world_conquest.py verifies territory IDs, coastlines and unchanged
codec. tests/test_world_ui.py covers Qt layout, browser multi-part polygons
and a complete local terminal turn. Native Ragtime canvas tests check action
placement from 320px width and 295px height, across all three play phases,
and verifies that territory cycling makes those compact controls playable.
