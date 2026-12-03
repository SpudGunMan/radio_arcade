# Globus Geography — local solo challenge

**Entry point:** Ragtime plugin → Radio Arcade → High scores → **🌐 Play Globus Geography** (or Radio Arcade's menu → Globus Geography · Solo). This is an entirely local game; only the *best finished score* is optionally advertised later in the existing score-gossip packet, when the user chooses to transmit or the normal idle-gossip policy allows it.

## How to play

Choose one difficulty: **Country name**, **Capital city**, **Callsign prefix**, or **DXCC entity**. You see a geographical clue and click **anywhere** on Globus to place your guess. A single click locks the answer. You then see the correct reference location, your guessed location and a great-circle line between them, along with the distance, elapsed seconds and points. Press **Next** for another clue. Ten questions make one scored run. **Skip** earns 0 for that round. Exiting midway never records a best score. Answer positions are not saved or sent over the air.

Scoring is deliberately continuous rather than all-or-nothing:

```
location_quality = exp(-great_circle_km / 2300)
speed_quality    = 0.25 + 0.75 * exp(-seconds_to_answer / 22)
question_points  = round(100 * difficulty_weight * location_quality * speed_quality)
run_score        = round(sum(question_points) / number_of_questions * 10)
```

Weights: Country name **0.70**, capital **0.82**, callsign prefix **0.93**, DXCC entity **1.00**. A perfect 10-round run can earn at most 700 / 820 / 930 / 1,000 respectively. The formula uses local monotonic time; no real-time radio connection is involved. One stable unified score ID **19 — Globus Geography** is shared across the four levels. The personal best is the highest *complete run* on the public 0–1,000 Arcade Points scale; its mode and average accuracy/time are local metrics.

The prompt's answer is always a **country or DXCC entity location**, even in capital mode. The player is locating the country, *not necessarily the capital city's actual position*. DXCC entities include island groups and dependent territories, so they are not always sovereign countries.

## How gossip handles solo scores

On completion, Radio Arcade stores performance under the existing version-2 personal-best scoreboard for game ID 19 with `result: solo`. The best only increases when a higher complete run is observed. The score-gossip protocol's **sender-owned solo-score annex rotates one solo best per sender-origin postcard**, while third-party scores rotate through pairs of game IDs under the original callsign. Globus Geography can propagate even when it falls below another player's highest multiplayer scores; it is no longer subject to a top-three or top-four relay limit. Receivers store it as an **unverified gossip claim attributed to the RF sender**, never the relayed operator. No question text, click locations, local timing traces, or complete answers are transmitted. Transmissions continue to require the ordinary deliberate/idle score-gossip policy; this game never triggers RF on its own.

## Sources, accuracy and reproducibility

The checked-in `radio_arcade/data/geo_challenge.json` is self-contained. The source builder, `tools/generate_geo_challenge_data.py`, takes four source files and needs **no third-party Python packages**:

- Callsign prefix / DXCC reference coordinates: Jim Reisert's CTY.DAT (https://www.country-files.com/cty/cty.dat), 340 distinct non-`*` active entities and primary prefixes, snapshot 2026-12-02. The source uses positive-west longitude; the generator converts it to standard positive-east longitude. CTY's reference point is **not necessarily the exact geometric centroid** of an offshore entity. DXCC mode therefore scores to that publicly referenced location.
- Sovereign-country geometry: Natural Earth `ne_110m_admin_0_countries.geojson` (https://github.com/nvkelso/natural-earth-vector/tree/master/geojson). Country mode scores to the geometric centroid of the country's **largest continuous land polygon**, to avoid overseas islands pulling a reference point into the open ocean. This is a reproducible, map-derived target, not a claim of political/legal border exactness.
- English country names / capital prompts: `country-json` datasets `country-by-capital-city.json` and `country-by-abbreviation.json` (https://github.com/samayo/country-json). The generator handles known aliases and excludes ambiguous capital names so a single clue cannot refer to multiple scored answers. A curated set of spelling/capital corrections is included in the generator.

Coverage in this snapshot: **210** country-name clues, **204** unambiguous capital clues, **340** callsign-prefix clues and **340** DXCC entity clues. The two country datasets have a few missing microstates, and country or prefix assignments can change. The generator logs uncovered entries so they can be reviewed during future data refreshes. Only generation/download uses the internet; playing requires no internet access.

## Globus dependency

Ragtime PR #250 merged these methods on December 2, 2026; the Radio Arcade bundle now vendors Python SDK **1.8.0** and checks the `globus: true` host hello capability before enabling gameplay. The game binds to click coordinates (`lat`, `lon`) **even when no mark is under the cursor**. Older Ragtime builds without the capability show the game selector but disable **Start** with a clear notice. All existing World Conquest games and their map controls continue unchanged; starting the solo game temporarily removes that local game's overlay only, not its underlying game state.

The final SDK's `GlobusClick` provides `lat` and `lon` for any click on the globe, including unmarked land and ocean. Radio Arcade listens only during the solo game and replaces the single reveal layer after each answer; geography marks are checked by Ragtime's `FakeRagtime` validator in the compatibility test suite. While a geography run is active, World Conquest's **Play on Globus** button is unavailable to prevent click collisions; the radio game itself remains unaffected.
