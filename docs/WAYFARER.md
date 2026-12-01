# Wayfarer — seeded, batched RF adventure (experimental)

Wayfarer is game type **18**, developed in `feature/new-table-games` with World Conquest.
All supported clients use `radio_arcade.games.wayfarer.WayfarerGame` as the
single authoritative rules engine. No Ragtime upstream modifications are needed.

## What is synchronized

The **existing 64-bit game instance ID** is the deterministic world seed, not
the one-byte game type ID. Rooms use SHA-256 with a versioned domain separator,
seed and 8-bit room index; peers derive the same 16 × 16 grid, room titles and
relic presence. The fixed generator is engine version 1, so changing the
algorithm requires a new rules/wire version rather than silently changing
an active world. No map or room text is transmitted. The START frame carries
an initial state snapshot containing the seed so peers can verify agreement.

An expedition is a sequence of **1–8 command bytes**, one byte per step:
`00 north`, `01 east`, `02 south`, `03 west`, `04 search`. Commands are applied
atomically in order and share one turn, one revision and one ACTION/COMMIT
exchange. Only legal paths within the 16 × 16 map are accepted. Shared relics
are claim-once; the first player to collect eight wins. This initial version
uses the normal Radio Arcade turn coordinator, **not** offline CRDT merge or
simultaneous asynchronous moves.

### Local composing

Desktop, web and terminal support `north 3, east, search` or `n 3 e take`. They preview the generated destination and relic collection locally;
web receives a 256-entry derived room-code array from its local service for
this purpose (never as an RF payload).
`look` is a local no-op and does not transmit. Web preflights map boundaries
before submitting. Desktop and terminal use the shared Python command parser.
Ragtime's native tab uses direction/search buttons to build the same byte
sequence with Undo, Clear and Transmit. Every client also offers preset
batched expeditions. Composing or clearing drafts causes no radio transmission;
only Transmit submits the action through the existing service.

The current full-state snapshot codec has an eight-byte seed, one bit for
each *generated relic slot* (rather than every possible room), positions and
scores. Snapshot size varies with the generated relic count: typically around
**23 bytes for two players** and **27 bytes for four players**, excluding roster
and transport framing. Recovery reconstructs full room ownership from that
compressed bitset plus the shared seed, and rejects nonzero padding bits.
The initial world description has no separate RF payload. Compact actions
and COMMITs have their ordinary Radio Arcade headers, retransmission and ACK
costs; the payload estimates are not measured over-the-air timing.

### Test/compatibility notes

- `python3 -m unittest tests.test_wayfarer -v`: deterministic worlds, parser,
  legal/illegal paths, duplicate relic protection, snapshot validation, and
  two-station broadcast convergence using simulated real transport frames.
- `python3 scripts/sync_ragtime_plugin.py`: refresh the Ragtime installable
  folder (including the rules engine and native UI).
- `python3 scripts/build_ragtime_plugin.py`: package the installable plugin.
- `node --check radio_arcade/web_assets/app.js`: web client syntax check.

This is a working **vertical slice**, not a finished MUD: no quest authoring,
NPC dialogue, free-roaming offline conflict merge, inventories, or procedural
combat yet. Character progression and local exploration remain synchronized
on normal turn boundaries. There are no hidden local items or private state.
