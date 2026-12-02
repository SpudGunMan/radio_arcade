# Wayfarer — local-first radio adventure (experimental)

Wayfarer is built-in Radio Arcade game **18**. New v3 games let every player
explore a shared **seed-generated** 16×16 world independently, *including while
TX is disabled*. There is **no separate RF check-in screen**: exploring
queues meaningful shared discoveries (unique relics, sigils, opened vaults)
in a persistent satchel. **The first two useful discoveries do not send.**
The **third useful discovery** triggers a batch; a contextual **Make camp**
action lets a player send a smaller batch when they choose.
**📡 appears only on the specific action that would initiate that RF batch**,
not on every action that can queue a change. **Walking, reading, map
discovery and journal entries never transmit.**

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

The default **typed expedition prompt** accepts up to **64 local commands**
at a time in the desktop, browser, terminal, and native Ragtime tab.
A **Compass & actions (optional)** drawer starts collapsed on all four
frontends; operators can expand it for clickable movement, discovery, and
puzzle commands. Ragtime's optional button draft composes eight at once.
Repeated local drafts use zero RF unless they meet the shared batch threshold
or explicitly make camp. Commands include `north 15`, `east`,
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

## User workflow — play the adventure

All four frontends lead with a **text expedition prompt** and a compact
journal/satchel status. Enter commands like `east 3, search` and press Enter
or **Set out**. The compass and contextual Search/Take/Solve controls are
under **Show compass & actions (optional)**, collapsed by default rather than
crowding the narrative. Desktop and browser preserve the text draft and the
drawer state through game refreshes. Ragtime's native canvas accepts typed
characters using its keyboard event API, with Backspace to edit and Enter
to play; no Ragtime core patch is required. The optional controls also
remain available for mouse-first users.

There is no separate 'RF check-in' primary action in v3.

- **Walk, look, and read:** local movement and journal persistence only,
  even with TX off. Clicking directions never transmits.
- **Search, take a sigil, or solve a vault:** queue a provisional change.
  The first two useful changes remain entirely local. The interaction that
  reaches **three useful pending events** sends one compact batch through
  coordinator arbitration (up to 16 events). This specific interaction gets
  **📡**, rather than every Search, Take or Solve action. A planned route
  can collect multiple discoveries in the same batch.
- **Make camp 📡:** this contextual in-world action appears once there
  is useful pending progress and the radio is available. It flushes a smaller
  batch without requiring a separate technical check-in screen.
- **TX off or previous send still pending:** gameplay continues locally;
  discoveries remain provisional in SQLite. On re-enabling TX, a future
  action reaching the batch threshold, or the explicit Make camp action,
  can send the saved changes. There is no periodic or startup transmission,
  and movement itself never flushes anything.
- **Queued vs. confirmed:** the client never labels an accepted RF queue
  as verified. Other players see globally confirmed claims only after
  the coordinator COMMIT; loss/restart recovery uses the existing
  persistence and snapshot convergence.

The public engine methods are:

- `play_wayfarer(session_id, commands)`: local expedition, followed by
  at most one conditional radio batch for an explicit shared-world
  interaction at the three-event threshold (or `commands="camp"`).
  Returns `radio: local|staged|queued|saved_offline|waiting_for_ack`.
  'staged' means SQLite only; 'queued' means submitted through the radio
  transport, *not* verified reception or completion.
- `explore_wayfarer(session_id, commands)`: legacy strictly-local
  expedition API (kept for compatibility and nontransmitting scripts).
- `preview_wayfarer(session_id, commands)`: local-only projection
  including `will_transmit`, computed by the same pure eligibility test as
  the sender. Browser icons use this authoritative result, and disable
  potentially transmitting controls until prediction is available.
- `checkin_wayfarer(session_id)`: lower-level, explicit batch API kept
  for existing third-party clients, tests and recovery tools.
- `wayfarer_journal(session_id)`: local journal.

The web client exposes `play_wayfarer` without the unconditional
TX-disabled gate, since a user must be able to move and save while offline.
Only the conditional shared batch enters normal transmission permission
checks. The UI distinguishes actions that can affect shared state rather
than suggesting that all expedition bytes travel over the air.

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
periodic check-in; sending only follows an explicit, RF-marked player
interaction and never a passive timer or movement.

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
