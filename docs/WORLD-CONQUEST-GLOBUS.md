# World Conquest on Ragtime Globus (optional)

**Status: adapter verified against the merged Globus API and SDK 1.8.0.**
Ragtime [PR #250](https://github.com/baitisj/ragtime/pull/250) merged into `main` on December 2, 2026. The existing World Conquest tab and its schematic coastal canvas map remain fully playable. When the running Ragtime host advertises `globus: true` during hello, and the bundled Python SDK is 1.8.0 or newer, **🌍 Play on Globus** is enabled in World Conquest's toolbar and More menu. With an older host, it remains visible but disabled. The actual merged SDK's `GlobusClick.mark` is a `(layer, id)` tuple (not the JSON `mark` object used on the wire).

## Interaction

- Click **Play on Globus** to overlay *the same match* on the Ragtime globe. Click **Stop playing on Globus** to remove Radio Arcade's three layers. This is a per-client local display preference, not a game option shared over RF. The existing map, action strip, keyboard controls, game rules, and protocol never change.
- The Globe's territory outlines use owner colors; its 42 army markers show army counts, with hover tips for the owner and territory. Clicking an area or army marker selects it **using the exact same code path as the native canvas polygon**. During an attack or fortification, a local selection layer shows source, destination and a path. The existing tab remains where the player allocates reinforcements and commits attacks or turn changes.
- New authoritative revisions repaint the ownership/army layers. A click, selection, or hover never calls `legal_action` or the Ragtime radio transport. Only the existing **Commit**, **Attack**, **End Attacks**, **Move** and **End Turn** buttons create RF game actions. Neither party requires Globus to play against the other.
- All overlay marks are local-only. A game can be played between one Globus-equipped player and one player using the existing canvas or other frontend.

## Data budget and compatibility

- The local GeoJSON contains 42 territories and 182 polygon parts (islands included), with 2,722 original coastline vertices. The adapter simplifies the outlines with a deterministic geometric tolerance and retains every island as a separately selectable area.
- Measured output from the initial geometry: **182 area marks + 42 army points = 224 marks and 1,375 locations**. Selection highlights and an attack path fit within the proposed 500-mark / 2,000-location limits, and no area exceeds the 64-place limit.
- **Only one match uses the overlay at a time**; opening another match's Globus view replaces the prior overlay. The button is disabled while a Globus Geography quiz is answering or revealing a location, so the same click cannot accidentally affect two games. Layers are removed when turned off, on plugin shutdown, or when the match is hidden or archived.
- No new data is transmitted over radio and no changes are made to the World Conquest game ID, deterministic state, wire format, or transition rules.
- The adapter uses the merged SDK 1.8.0 methods (`globus_layer`, `globus_remove`, `on_globus_click`) and requires the `has_globus` flag negotiated at hello, not just SDK methods existing on an unsupported host. Callback handlers bind after host capability negotiation.

## QA

Tests cover geometry budget validation, RPC mark/layer validation with Ragtime's **actual SDK 1.8.0 `FakeRagtime`**, the real `GlobusClick` tuple shape, hover-less selection, source/target planning, unsupported-host fallback, native tab controls, and two-station game actions. An actual graphical Globus interaction and live RF test remain separate hardware/UI checks; no RF payload or game-state protocol changed.
