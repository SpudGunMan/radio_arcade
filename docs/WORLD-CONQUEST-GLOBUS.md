# World Conquest on Ragtime Globus (optional)

**Status: compatibility-gated adapter implemented; real Globus API not shipped yet.**
Ragtime [PR #250](https://github.com/baitisj/ragtime/pull/250) is currently a **draft, docs-only proposal**. The existing World Conquest tab and its schematic coastal canvas map remain the normal, fully functional way to play. After Ragtime ships `globus.layer`, `globus.remove`, and `on_globus_click`, an enabled **🌍 Play on Globus** button appears in the World Conquest tab toolbar and its More menu. Before then, the button is displayed but disabled with an explanatory tooltip.

## Interaction

- Click **Play on Globus** to overlay *the same match* on the Ragtime globe. Click **Stop playing on Globus** to remove Radio Arcade's three layers. This is a per-client local display preference, not a game option shared over RF. The existing map, action strip, keyboard controls, game rules, and protocol never change.
- The Globe's territory outlines use owner colors; its 42 army markers show army counts, with hover tips for the owner and territory. Clicking an area or army marker selects it **using the exact same code path as the native canvas polygon**. During an attack or fortification, a local selection layer shows source, destination and a path. The existing tab remains where the player allocates reinforcements and commits attacks or turn changes.
- New authoritative revisions repaint the ownership/army layers. A click, selection, or hover never calls `legal_action` or the Ragtime radio transport. Only the existing **Commit**, **Attack**, **End Attacks**, **Move** and **End Turn** buttons create RF game actions. Neither party requires Globus to play against the other.
- All overlay marks are local-only. A game can be played between one Globus-equipped player and one player using the existing canvas or other frontend.

## Data budget and compatibility

- The local GeoJSON contains 42 territories and 182 polygon parts (islands included), with 2,722 original coastline vertices. The adapter simplifies the outlines with a deterministic geometric tolerance and retains every island as a separately selectable area.
- Measured output from the initial geometry: **182 area marks + 42 army points = 224 marks and 1,375 locations**. Selection highlights and an attack path fit within the proposed 500-mark / 2,000-location limits, and no area exceeds the 64-place limit.
- **Only one match uses the overlay at a time**; opening another match's Globus view replaces the prior overlay. Layers are removed when turned off, on plugin shutdown, or when the match is hidden or archived.
- No new data is transmitted over radio and no changes are made to the World Conquest game ID, deterministic state, wire format, or transition rules.
- The adapter uses only methods described in PR #250 (`globus_layer`, `globus_remove`, `on_globus_click`) and does not attempt calls on older Ragtime plugins. It binds after host capability negotiation as well as at plugin construction.

## QA before enabling by default

Tests include geometry budget validation, mocked PR #250 Globus overlay/click events, source/target planning, fallback behavior, real Ragtime native-tab button integration, and a two-station game action simulation. They **cannot** confirm that a real Globus build handles area shape projection and hit-testing correctly until the PR includes code. No live RF test was done for this feature; it introduces no RF payload changes.
