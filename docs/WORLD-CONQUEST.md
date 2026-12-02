# World Conquest — Radio Arcade game ID 17

World Conquest is a 42-region, open-information territory strategy game inspired by classic conquest board games. Its first ruleset is simplified; it is not every commercial Risk rule.

## v1 rules

Two to six stations play. Two players each control 14 regions and encounter 14 defensive neutral regions; otherwise each player gets an even share and any remainder starts neutral. Player territories begin with three armies; neutrals with two. A fresh coordinator-generated random seed is included in the initial shared state. All subsequent combat dice are deterministically derived from the synchronized RNG state.

Reinforcement bonuses are at least three armies, or one per three controlled territories, plus continent bonuses of 5/2/5/3/7/2 for North America, South America, Europe, Africa, Asia and Australia. Each player sends one full reinforcement allocation per turn. An attack sends one border action and simulates all dice rolls until capture or until the attacker has one army left. Attacker throws up to three dice, defender up to two; the defender wins ties. A capture transfers armies, leaving at least one in the source. A single optional fortification may move up to 255 armies through a path of connected friendly territories. Capture all 42 regions to win.

Cards, trade-ins, simultaneous orders, hidden information, alliances and alternative win conditions are not included in v1. Incompatible changes need a new game ID or negotiated game-specific version.

## Binary snapshot and actions

The baseline state is **53 bytes**: version (1), player count (1), active seat (1), phase (1), remaining reinforcements (1), round (2), dice RNG (4), and 42 one-byte territory records. Each record uses three bits for owner (seat 0–5, or neutral 6) and five for army count 1–30. A value of 31 marks an overflow extension, stored as unsigned base-128 encoding of count minus 31. This preserves exact counts through 65,535. Extensions appear in stable territory order.

Moves, excluding Radio Arcade envelope:
- 10 + territory: reinforce this region with the entire pool (2 bytes)
- 11 + territory/count pairs: allocate all reinforcements (3–85 bytes)
- 20 + source + target + dice + occupation: resolve one complete border battle (5 bytes)
- 30: end attacks (1 byte)
- 40 + source + target + count: one connected fortification and end turn (4 bytes)
- 41: end turn (1 byte)

All packets are ordinary Radio Arcade v6 ACTION and COMMIT records, with START and SNAPSHOT for recovery. Five- and six-player matches use full envelopes because the compact header can identify only four seats.

## Local geo assets and future Globus

The bundled asset is at radio_arcade/games/data/world_conquest_regions.geojson. It contains 42 schematic territory polygons, stable IDs, geographic centers, continents and adjacency. The polygons are intentionally illustrative, **not real political borders**. Regenerate using:

    PYTHONPATH=. python3 scripts/build_world_conquest_geo.py

Desktop, web and native Ragtime clients use these same polygons through the local view model; they never go on air. A future Globus layer would register each polygon once, then update fill color, army labels and selection. No new radio protocol is needed.

## QA

    python3 -m unittest tests.test_world_conquest -v
    PYTHONPATH=integrations/ragtime:. python3 -m unittest tests.test_ragtime_native_tabs -q
    python3 scripts/sync_ragtime_plugin.py --check
    node --check radio_arcade/web_assets/app.js

These checks use fake stations/offline clients and do not transmit RF.

## Shared desktop preview (practice mode only)

The feature branch includes a standalone noVNC container, deliberately kept
separate from existing Radio Arcade/Ragtime desktops:

    docker compose -f compose.world-desktop.yaml -p arcade-world up -d --build --wait

The test profile runs the *real* desktop UI as station PLAYER in local
practice mode, with no access to a rig, KISS host, or physical radio. Its
game data lives in a dedicated Compose named volume and persists between
restarts. The Compose host port defaults to **6082** on the **LAN interface
10.168.1.109** (override with DESKTOP_BIND). The noVNC session is **passwordless**
to match the established desktop-dev-novnc agent-test workflow; no password
file is mounted, and native VNC stays on container loopback. Restrict access
at the LAN/firewall or reverse proxy: do not publish the unauthenticated VNC
session to the public Internet. The existing NetBird reverse proxy may still
have its *own*, separate access controls. Use the direct LAN URL for
passwordless testing: http://10.168.1.109:6082/vnc.html?autoconnect=1&resize=scale.

To access the demo, open
https://radio-arcade.ag7su.com/vnc.html?autoconnect=1&resize=scale
from the trusted LAN. To stop without deleting saved games:

    docker compose -f compose.world-desktop.yaml -p arcade-world stop

This is an optional development harness, not a prerequisite for playing
World Conquest in normal Radio Arcade desktop/web/Ragtime clients.
