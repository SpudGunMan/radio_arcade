# Wayfarer — local-first radio adventure (experimental)

Wayfarer is built-in Radio Arcade game **18**. New v3 games let every player
explore a shared **seed-generated** 16×16 world independently, *including while
TX is disabled*. Players deliberately **Check in** only when there are
meaningful shared changes (unique relics, sigils, opened vaults). **Walking,
reading, map discovery and journal entries are never RF events.**

The code is in the same `feature/new-table-games` branch as World Conquest.
Desktop, web, terminal and Ragtime native tabs share the same authoritative
Python rules engine. Ragtime needs no upstream changes.

## Seeded deterministic content

The existing 64-bit game instance/session ID is the shared world seed. Peers
independently regenerate 256 room descriptions, relics, four unique sigils,
four puzzle vaults and their inscriptions from fixed/versioned SHA-256 domain
separators. World generation does not use platform PRNGs or Python's salted
`hash`. Room prose, coordinates and puzzle answers do **not** travel over RF.

The current quest objective is eight relics and one opened vault. Sigils are
claimed once and are globally owned by one player; a matching confirmed sigil
is required to open a vault. The answers to inscriptions are calculated locally.
As in many cooperative game clients, this is **not an anti-cheat system**: the
coordinator confirms the shared item ownership and vault prerequisites, but
does not transmit or cryptographically prove the route taken or riddle answer.

## Two layers of state

**Local (SQLite only):** per-station position, examined/discovered rooms, an
optional room note, an ordered queue of provisional unique-object claims, and
reconciliation feedback. The `wayfarer_visits` and `wayfarer_local` tables are
indexed by session and callsign. Entries survive restarts and never enter a
START, ACTION, COMMIT, or SNAPSHOT frame. Reopening a session does not cause
continuous SQLite writes.

**Shared (reconciled by the existing coordinator):** seed, compact per-player
relic counts, claimed relic bitmap, owner bitmaps for four unique sigils, four
opened-vault flags, and completion. **Player coordinates are not transmitted**
in v3. Shared changes are checked against current authoritative state, and
coordinator commits are replayed deterministically by all peers.

Local exploration is optimistic: a newly picked-up sigil or discovered relic
is **provisional** until check-in. Two players may believe they collected the
same object while disconnected. The **first accepted coordinator check-in
wins**. Others automatically rebase their local pending queues when they
receive a newer COMMIT/SNAPSHOT, discarding settled or dependent impossible
claims. Reconciliation generates no outbound traffic.

## Actions and airtime

Text frontends accept up to **64 local commands** at a time. Ragtime's native
button draft composes eight at once; multiple local drafts can be played
back-to-back, still using zero RF. Commands include `north 15`, `east`,
`search`, `take sigil`, `answer west`, and `look`, `read`, `inventory`, `map`,
`journal` for local inspection. V1/v2 legacy radio expeditions retain their
original **eight-byte** command limit.

V3 check-in action bytes use this separate, versioned format:

| Bytes | Meaning |
| --- | --- |
| `FE` | V3 check-in batch marker (avoids confusion with old movement bytes) |
| `00 room` | Claim an unclaimed seed-generated relic at room 0–255 |
| `01 slot` | Claim one of four unique sigils (`slot` 0–3) |
| `02 slot` | Open one of four vaults (owned sigil required) |

One check-in can carry **up to 16 events**; even the maximum 8 scored relics,
4 sigils, and 4 vaults fits in **33 action bytes**. One unique-world event
requires **3 application bytes**, including the marker. Already confirmed
claims, contested claims and unnecessary extra relics are omitted before
transmission. An empty queue sends **zero bytes** and doesn't key the radio.
On-air usage is higher once envelope, group framing, retransmissions and
channel setup are counted; these numbers are application payload sizes, not
measured transmission durations. The transport still performs an ACTION and
COMMIT exchange as needed.

A typical sampled v3 2-player full state snapshot is **24–26 bytes**, before
player-roster and transport overhead. V2 snapshots had replicated positions
and were roughly 26–28 bytes; v3 removes those positions. The seed is
intentionally repeated in the snapshot for standalone recovery and validated
against the game instance ID.

## User workflow

Every UI has two separate operations: **Explore locally / no RF** and
**Check in shared changes / RF**. The screen shows provisional versus
confirmed world changes, local room descriptions, an inventory and the number
of queued shared events. TX can be disabled during exploration; a check-in
requires TX permission. Check-ins are not triggered by location changes,
periodic timers, app startup or keyboard input.

The public engine methods are:

- `explore_wayfarer(session_id, commands)`: persist local position, visits and
  speculative events; no radio send
- `preview_wayfarer(session_id, commands)`: preview a route and journal visits
  without moving the local character or sending RF
- `checkin_wayfarer(session_id)`: coalesce and send only useful shared changes;
  if none remain, return with no transmission
- `wayfarer_journal(session_id)`: read that station's local journal

The web client uses matching non-transmitting `explore_wayfarer` and
`preview_wayfarer` API commands. The `checkin_wayfarer` command obeys the
normal TX-disabled gate. The Ragtime plugin uses the same service API and
native tab controls rather than bypassing the coordinator.

## Convergence and limits

The coordinator provides **serialization at check-in**, not lockstep turns.
All participants may check in whenever the latest shared revision is known.
If a check-in races with a different commit or a packet is lost, the persisted
local pending queue survives; snapshot recovery and explicit re-check-in
restore convergence without dropping local discoveries. Previously confirmed
claims are idempotent and never double-award points. Check-in conflicts can
change optimistic inventory and treasure; this is explicitly visible.

Snapshots **v1 (original relic-only)** and **v2 (sequential puzzle game)** are
still readable and playable with their original turn rules. New sessions
start with **v3**. Older clients cannot interoperate in the same v3 session:
the snapshot version and check-in marker change together and must not be
silently mixed. No world or protocol auto-upgrade of an active v1/v2 game is
attempted.

Current limitations: no optional shared presence/positions, NPC conversations,
trading, shared combat, or anti-cheat proof of route. There is no background
periodic check-in. The explicit check-in is intentional to minimize airtime.

## Validation

`python3 -m unittest tests.test_wayfarer -v` exercises deterministic worlds,
v1/v2 compatibility, v3 binary codecs, zero-RF long exploration, durable
journals, disabled TX local exploration, out-of-order and duplicate claims,
two-station convergence, lost COMMIT recovery, and browser command parsing.

`python3 scripts/sync_ragtime_plugin.py --check` validates the installable
source mirror, and `python3 scripts/build_ragtime_plugin.py` creates the
standalone plugin ZIP. `node --check radio_arcade/web_assets/app.js` checks
browser JavaScript syntax. RF airtime and interactive Textual UI are not yet
bench-verified in this development pass.
