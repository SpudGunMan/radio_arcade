# Wayfarer — seeded adventure with local journal (experimental)

Wayfarer is built-in game type **18**, developed in `feature/new-table-games`
alongside World Conquest. All frontends use the same authoritative Python game
engine; Ragtime requires no upstream modifications.

## Deterministic world, no map airtime

The existing **64-bit game instance ID is the seed**. Each station derives a
16 × 16 world, narrative room descriptions, four unique collectible sigils,
four matching inscription-vault puzzles, and relic locations from versioned
SHA-256 hashes. Nothing about the static world is transmitted. Generation
and puzzle answers are platform-independent and repeatable. UI metadata
(room codes, object coordinates, answers) is reconstructed *locally*; it is
not transmitted as part of the radio protocol.

New games use **version 2** snapshots. Version 1 snapshots are still decoded
and playable under their original search-only rules; they are never silently
upgraded into the new adventure. New game versions require upgraded peers;
older v1 clients will reject v2 START snapshots rather than silently diverge.

## Actions and puzzles

An expedition is an atomic sequence of **one to eight action bytes**:

| Byte | Action | Text commands |
| --- | --- | --- |
| `00`–`03` | Move N/E/S/W | `north 3`, `e 2`, etc. |
| `04` | Search for relic | `search` |
| `05` | Take a unique sigil | `take`, `take sigil`, `get key` |
| `06`–`09` | Answer vault inscription N/E/S/W | `answer north`, etc. |

A seed determines the matching sigil for each vault and which direction its
inscription requires. Only a player carrying that sigil can open its vault.
A locked vault's relic cannot be collected until opened. Sigils and vaults are
shared and cannot be claimed twice. Winning requires **eight relics and at
least one open vault**. The player continues taking normal sequential turns
until the objective is met. No independent simultaneous moves or CRDT merge
are claimed yet.

`look`, `inspect`, `read`, `inventory`, `map` and `journal` are *local* commands.
Composing, inspecting, discarding or previewing a draft does not key the radio.
Sending a draft uses the existing ACTION/COMMIT and reliable synchronization
path once for the whole expedition, not once per local command. Actual airtime
also depends on framing, ACKs, preambles and retransmissions.

## Persistent local journal

The SQLite `wayfarer_visits` table stores observed room IDs by session and
callsign, whether a room was confirmed in shared play, an optional local note,
and first-observed timestamps. Draft preview records rooms as **provisional**;
confirmed shared movement marks current rooms as **confirmed**. These local
records never appear in a START, ACTION, COMMIT or SNAPSHOT payload. Writing
is idempotent so repeatedly opening a game or repainting a native Ragtime tab
does not continuously write to SQLite.

`ArcadeService.preview_wayfarer(session_id, text)` does deterministic validation
and saves the local journal without radio transmissions. Web exposes
`preview_wayfarer` as a **non-transmitting** API command; the browser also
has a dedicated *Inspect & save in journal* button. Desktop and Textual use
this same service; Ragtime's native direction/search/sigil/answer buttons
build a local draft with Undo, Clear and Transmit controls.

## Binary state budget

The version 2 snapshot has version, roster count and turn (3 bytes), the seed
(8 bytes), one position and score per player (2 × players), one inventory
bitmask per player, one shared vault mask (1 byte), plus **one claim bit per
generated relic position** (instead of all 256 rooms). For the tested seeds,
two-player snapshots were **26–28 bytes** and four-player snapshots **32–34
bytes**, before roster and transport overhead. Version 1 snapshots used
22–24 bytes with fewer game features. All UI narrative and journal state is
excluded from the radio payload.

## Testing

- `python3 -m unittest tests.test_wayfarer -v` validates deterministic worlds,
  codecs, legacy compatibility, parser, puzzle/vault/inventory logic,
  duplicate ownership, no-TX journal writes, restart persistence, web no-RF
  inspection, dropped COMMIT recovery and two-station convergence.
- `python3 scripts/sync_ragtime_plugin.py --check` checks the bundled plugin.
- `python3 scripts/build_ragtime_plugin.py` packages a new installable ZIP.
- `node --check radio_arcade/web_assets/app.js` checks browser syntax.

This is still a **vertical slice**, not a finished MUD. NPC conversations,
trading, cooperative combat, free-form authored quests, and conflict-free
simultaneous offline play remain future work. Current remote play is
sequential with explicit synchronization points.
