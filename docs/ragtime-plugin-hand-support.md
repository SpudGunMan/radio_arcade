# Radio Arcade: Ragtime plugin Hands

Implemented against Ragtime PR #240 (merge `67e938f`), using the vendored
upstream Python SDK and the manifest's `"hands": true` permission. No Ragtime
source changes or direct modem access are required.

## Protocol

**Default (new Ragtime plugins):** the on-air App 1 payload is just
**three bytes**, not a Radio Arcade v6 envelope:

| Byte | Value | Meaning |
| --- | --- | --- |
| 0 | `0xfc` | Compact Ragtime CQ family (not an ordinary v6 game ID) |
| 1 | `0x01` | Compact CQ format version 1 |
| 2 | `01..ff` | Requested game ID, `ff` = any game |

The outer Ragtime App record supplies the sender callsign. Its Hands-window
metadata supplies round ID, delay, channel count, attribution and response
permissions. The receiver validates all of these fields and **reconstructs
the conventional v6 ROLL_CALL in memory**, then passes it into the same
Arcade discovery service. No new network Hand response format or timing
code is needed. Compact payloads are only accepted on broadcast, non-sealed
Ragtime App messages with a valid Hands window. Other App messages and
standalone KISS transports cannot use this short format.

**Compatibility:** The old 26-byte v6 ROLL_CALL still receives unchanged,
and can be sent intentionally via the native plugin's **Legacy CQ** button
or the full app's Legacy CQ control. Older Radio Arcade plugins cannot
interpret the new compact format, so operators working with older stations
must choose Legacy CQ. No duplicate legacy packet is sent by default,
because that would largely defeat the airtime improvement. When Hands are
unavailable or unsupported for a game, the existing fallback CQ_REQUEST
path remains unchanged.

Ragtime's `send(..., hands=...)` still opens the window. The sender's local
round ID is not the host's round; outgoing callbacks keep using the original
v6 state, while the receiver reconstructs its round from Ragtime's
authenticated App Hands metadata. Receivers pass the actual heard message to
`raise_hand`; Ragtime assigns the slot/channel, checks operator permission,
and reports state. The plugin waits for the outgoing window to end before
draining its next App record.

### On-air byte and airtime budget

The actual AG7SU CQ at 19:20 PST on 2026-12-01 in `fsk8w50-r1/3` was:

| Element | Original | Compact |
| --- | ---: | ---: |
| Radio Arcade App payload | 26 B | **3 B** |
| Ragtime App record overhead | 20 B | 20 B |
| Bundled Ragtime Hello (when due) | 40 B | 40 B |
| Frame marker | 1 B | 1 B |
| **Total Data2G frame when Hello is due** | **87 B** | **64 B** |
| Estimated burst with Hello | **44.82 s** | **32.02 s** |
| Estimated burst without Hello | 32.02 s | **19.22 s** |

These are modeled against the mode's 38-byte codewords and reported
codeword timings; only the original 44.82 s / 45 s was confirmed over RF.
The Hello is a Ragtime broadcast scheduling decision, not an Arcade byte.
Ragtime's own native RollCall already skips bundling a due Hello and sends
it later. Applying that existing pattern to App Hands transmissions would
let the compact CQ reliably fit one data codeword even when Hello is due,
but requires a separate Ragtime core change and is *not included here*.

The full raw 63-bit standalone discovery word remains unchanged. Ragtime
already encodes the callsign in its outer Hand, leaving 32 application bits:

| Bits | Meaning |
| --- | --- |
| 31–26 | Heard S/N (existing Arcade 6-bit encoding) |
| 25–24 | Availability (0 not looking, 1 looking, 2 in game, 3 busy) |
| 23–8 | Interest bitmap, game IDs 1–16 |
| 7–1 | Format marker (0xA0 masked by 0xFE) |
| 0 | Auto-reply opt-in |

Unknown formats and unresolved hash-only identities are ignored. The
application trusts the sender and channel attribution provided by Ragtime,
not a duplicated callsign or the standalone channel hash. Only callbacks
attached to the active outgoing window can populate the match list. A reply
is raised only while explicitly opted in, looking for players, and interested
in the requested game. No background broadcast or game invitation occurs.

## Compatibility and verification

When the host does not advertise Hands (or the requested game ID exceeds
16), CQ uses the existing v6 CQ_REQUEST App-record fallback. Hand-enabled
calls open one Hands window without a second legacy CQ. A CQ is not considered on-air until Ragtime reports actual transmission.
Ragtime may have authorized the plugin to use Hands without the Data2G host
currently demonstrably supporting Hands. Ragtime intentionally requires a
REF from a decoded burst before it marks a Data2G host as Hands-capable,
because there is no explicit capability-query command. This means a capable
host may initially appear unavailable until some burst has been received.
In that case the `hands_unavailable` pre-transmission rejection
**does not leave the CQ spinning**. The original Hands request was rejected
before RF. Radio Arcade submits **exactly one ordinary broadcast
`CQ_REQUEST`** without a Hands window, so a peer can reply with a
directed game invitation. When a later decoded burst provides the missing
`REF`, the next *operator-requested* CQ uses the normal compact
broadcast-plus-Hands sequence. The plugin does not transmit on startup or
use a dummy probe.

**There is no Cancel CQ control and no new expiration timer.** Ragtime's
published SDK does not permit withdrawal of accepted Outbox records.
The existing locally bounded retry behavior for *rejected* CQ requests
remains; it cannot be interpreted as cancellation of anything accepted
into Ragtime. Accepted sends continue to report their actual
channel/budget/hold reason rather than an undifferentiated 'pending'.
The active Hands window ends on Ragtime's completion callback, not an
Arcade timer.
Permanent refusals are displayed. Results expire after
15 minutes, and a directed invite requires operator confirmation.

Two-station SDK FakeRagtime tests exercise the manifest-compatible API, a
real host-managed simulated Hand window, compatible and incompatible replies,
default silence, and explicit game invitation. Raw standalone discovery
regression tests remain separate. Live RF and the new native Ragtime Qt host
are not yet verified.
