# Radio Arcade: Ragtime plugin Hands

Implemented against Ragtime PR #240 (merge `67e938f`), using the vendored
upstream Python SDK and the manifest's `"hands": true` permission. No Ragtime
source changes or direct modem access are required.

## Protocol

The existing Arcade `ROLL_CALL` App 1 frame carries the requested game (255 =
any), a local round ID, requested delay and channel count. It must fit one
unsealed broadcast App record. Ragtime's `send(..., hands=...)` opens its
window. The local round ID is not the host's round; outgoing callbacks map
the host window to the initiating Arcade round. Receivers pass the actual
heard message to `raise_hand`; Ragtime assigns the slot/channel, checks
operator permission, and reports state. The plugin waits for the outgoing
window to end before draining its next App record.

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
16), CQ uses the existing legacy App-record path. Hand-enabled calls open
one window without an additional legacy CQ. A CQ is not considered on-air until Ragtime reports actual transmission.
Ragtime may have authorized the plugin to use Hands without the Data2G host
currently demonstrably supporting Hands. Ragtime intentionally requires a
REF from a decoded burst before it marks a Data2G host as Hands-capable,
because there is no explicit capability-query command. This means a capable
host may initially appear unavailable until some burst has been received.
In that case the `hands_unavailable` pre-transmission rejection tells the
operator to listen for a REF and retry CQ; the CQ
is **stopped without any RF**, instead of retrying every five seconds forever.
Other retryable pre-transmission refusals are identified and retried locally
for at most two minutes; no duplicate RF CQ is transmitted. Accepted sends
queued inside Ragtime show their actual channel/budget/hold reason instead of
an undifferentiated 'pending'. The active window ends on Ragtime's Hands
completion callback, not an Arcade timer.
Permanent refusals are displayed. Results expire after
15 minutes, and a directed invite requires operator confirmation.

Two-station SDK FakeRagtime tests exercise the manifest-compatible API, a
real host-managed simulated Hand window, compatible and incompatible replies,
default silence, and explicit game invitation. Raw standalone discovery
regression tests remain separate. Live RF and the new native Ragtime Qt host
are not yet verified.
