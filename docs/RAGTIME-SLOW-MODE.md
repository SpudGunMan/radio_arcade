# Radio Arcade on slow Data2G FSK

Radio Arcade uses Ragtime App 1; Ragtime controls the radio, PTT, modulation, and airtime budget. The plugin cannot override that budget.

## Ragtime airtime budget

At the current Ragtime head, each plugin is limited to **60 seconds of estimated D2G airtime in a rolling 10-minute window**. There is also a 30-second gap between unprompted broadcasts. Operator actions and recently addressed replies bypass the *gap* but still pay against the budget. Currently the plugin settings dialog does **not** expose the budget for adjustment, even though the Ragtime docs describe it as adjustable. Any budget adjustment requires upstream Ragtime work.

The native Radio Arcade tab now reports Ragtime's real outgoing states: waiting for channel, session busy, held/receive-only, waiting for airtime budget with estimated remaining time, rejected, or transmitted. An Arcade game-level "transmitting" notification is not proof of PTT.

## Compact Ragtime-specific game records

Ragtime App 1 already names the sender, and directed messages name the recipient. The original full v6 Radio Arcade envelope repeats those callsigns. For Ragtime broadcast App messages only, FB-prefixed short envelopes omit that duplication:

| Frame | Bytes | Meaning |
| --- | ---: | --- |
| FB 01 kind game session-u64 | 12 | INVITE, ACCEPT, CANCEL_INVITE, JOIN_REQUEST (no payload, seq or revision) |
| FB 01 kind game session-u64 seq-u16 rev-u16 payload | 16 + payload | Other ordinary packets |
| FB 02 START game session-u64 state | 12 + state | Two-player directed START, roster=(source,destination) |
| FB 02 SNAPSHOT game session-u64 seq-u16 rev-u16 state-len state trailer | 17 + state + trailer | Two-player directed SNAPSHOT |
| FB 03 ACTION game session-u64 seq-u8 action | 13 + action | Directed move, actor=source, rev=seq-1 |
| FB 03 COMMIT game session-u64 seq-u8 actor-side action | 14 + action | Directed commitment, rev=seq, actor=source or recipient |
| FB 03 ACK game session-u64 seq-u8 acknowledged-kind | 14 | Directed ACK for a move or commitment |

Kind and game are one byte each. All other full v6 record types remain supported as needed. On reception, Ragtime's outer attributed sender and recipient are used to rebuild a canonical full v6 Packet *before* the game engine, spectator monitor, or chat notice handling. Unexpected versions, missing attribution, malformed/truncated lengths and mismatched source information are rejected. KISS and other transports retain the unchanged full v6 form.

**Compatibility:** Existing older Radio Arcade Ragtime plugins cannot decode the FB short format. Current plugins receive both old and new. To work with an older peer, open the native Radio Arcade Find Players view and turn on **Legacy game packets · older Radio Arcade clients**. This persistent checkbox restores full v6 *outgoing game packets*. The independent **Legacy CQ** button still selects the earlier 26-byte Hands CQ; the two compatibility settings are separate. There is no redundant dual transmission by default.

## Measured improvements in the Python encoder

| Packet | Full v6 | Ragtime short |
| --- | ---: | ---: |
| Two-player invite | 27 B | 12 B |
| Acceptance | 27 B | 12 B |
| Tic-tac-toe START | 47 B | 17 B |
| Tic-tac-toe snapshot | 48 B | 23 B |
| Sample move ACTION | 35 B | 14 B |
| Sample move COMMIT | 35 B | 15 B |
| Sample move ACK | 27 B | 14 B |

This is Radio Arcade App payload before Ragtime's outer record, a due Hello, or Data2G framing. In fsk8w50-r1/3 (38 data bytes per codeword), Ragtime models 19.22 s with one data codeword, 32.02 s with two, 44.82 s with three, etc. A 12-byte invitation can fit one data codeword when not bundled with Ragtime Hello.

The separate Ragtime branch feature/plugin-hello-airtime reduces unexpected Hello-related codewords by deferring due Hello when it makes a short App burst more expensive, with a bounded 3-minute deferral. That is a *Ragtime core change*, not part of the Radio Arcade plugin or an unannounced change to installed stations.

Tests exercise round trips, two fake Ragtime stations playing a complete game, lost-state snapshot recovery, spectator receive-only mode, old-format fallback, and queue status. No RF transmissions are initiated by these tests.

## 2026-12-02: Seeded game setup and low-priority community scores

The Ragtime-only `FB 04` codec reduces direct two-player START records to 13 bytes for UNO, Poker, Battleship, Wayfarer, and several fixed-start games, 14 bytes for Scorched Earth, or 17 bytes for World Conquest. A byte-for-byte regenerated-state check rejects any initial state that cannot be encoded losslessly; older canonical frames and full recovery snapshots remain supported. Compatibility requires two updated peers (or selecting Legacy game packets).

`SCORE_GOSSIP` postcard records carry four sender game high scores or three relayed scores in 19–20 bytes of application data in common cases; the Ragtime short wrapper adds 16 bytes. They are **unverified** word-of-mouth claims, never a play-dependent commitment. Auto gossip now runs only on a prolonged *local turn* (3 minutes after local turn began, 90 seconds after the last observed Arcade RX/TX), with a 30-second cancel window and 45-minute minimum repeat interval. Pending moves/outbox items, a busy Ragtime App queue or a not-ready/held Ragtime broadcast path, incoming Arcade traffic or making a move invalidate the countdown. The web global strip, desktop strip, and Ragtime native controls show the countdown with Cancel. No idle/background automatic gossip between matches and no transmit from observers. Manual gossip may transmit between games or on our turn if no game delivery is pending. Radio silence is inferred from Arcade App activity; only Data2G/Ragtime can arbitrate real RF availability. The goal is to avoid wasting a scheduled low-rate burst on score traffic when it can delay a game move.

**Progress UI contract:** the Radio Arcade desktop and web clients show global *submit/queued/awaiting commit/idle* phases. The engine's `transmitting` event is an application-to-transport handoff, **not a verified on-air start or completion timestamp**. The progress bars are indeterminate until a transport supplies real RF timing. Never claim a fabricated percent of radio airtime.

### Web companion and shelved games

Ragtime's **Actions → Open Radio Arcade in browser** and each game tab's
**More → Open this game in browser** open the existing plugin-owned localhost
web server (normally an ephemeral 127.0.0.1 port). The browser uses the same
live game service and modem, never a competing TX process; game links target
the selected match. The full desktop action remains separate. The browser
must run on the same computer as the Ragtime plugin.

Signal Siege is temporarily shelved from all normal new-game catalogs,
including Ragtime and the other frontends, while retained for future work.
The stable on-wire ID and the implementation stay installed so old games and
received messages can still be read; developer/internal APIs still have it.

### Manually compact the desktop Active Table header

The PySide6 desktop client has a **▴ Compact / ▾ Details** toggle next to the
current game title. Compact forces the short *table-header* breakpoint even in
a tall/wide window: it hides the decorative Active Table header and subtitle,
replaces the large scoreboard with its small summary, and tightens the center
panel padding. Turn information, menu actions, and the RF transmission status
remain accessible. This is a local presentation choice, transmits nothing,
and persists per callsign. The responsive short-window layout still applies
normally when the operator has not forced compact mode.

## 2026-12-02: World Conquest Classic seed and performance scoring

Opt-in World Conquest rules state v3 uses `FB 04` START option `14` plus the
same four-byte seed as quick option `12`. Both directed STARTs remain 17 bytes
before Ragtime overhead. The same deterministic map can reconstruct proper
Risk setup army budgets, public card hands and draw order; game rules are
versioned so v1/v2 peers keep their old game interpretation. Card trades add
four action bytes before existing compact App framing.

`SCORE_GOSSIP` payload v2 switches cumulative totals to **best single-match
Arcade Performance** (0–1,000) without growing the postcard. A score is earned
from win/draw/loss outcome, a pace reward for efficient committed actions, and
game-specific objectives (e.g., retained armies/territories/continents). The
source stores exact breakdowns locally; radio gossip only repeats game IDs and
scores as unverified claims. Payload v1 continues to mean legacy cumulative
career totals and is never silently mixed with v2 performance bests. Earlier
receivers that cannot decode v2 can ignore it. Radio idle gossip behavior is
otherwise unchanged.

## 2026-12-02: Rotating solo-game personal bests and cross-station score relays

`SCORE_GOSSIP` v3 can carry two score subjects in **one** RF packet: at
most two normal scores (which may be relayed from another station), plus at
most one packet-sender-owned solo-game personal best. The station rotates
callsigns and the games for each callsign, preserving low-ranked scores;
only a sender-origin postcard includes the solo annex to avoid duplicates. Each solo
entry is one game ID and a u24 0–1,000 Arcade Performance score. A new solo
quiz such as Globus Geography (game #19) can be present even if it is not
registered as an RF game; completed 1-player sessions are also recognized.
There is no quiz-traffic radio session. Nothing about target countries,
answer locations, player guesses or timing details is broadcast.

One solo record adds six bytes to the prior postcard (version/score-format
byte, count byte, game ID and u24 score). A solo-only one-game postcard is
nine payload bytes. Solo scores rotate one game per sender-origin postcard;
regular postcards carry at most two per-game entries, and no packet exceeds
the existing 200-byte gossip payload cap. Unsent games continue in the next
eligible postcard opportunity, even across application restarts. Existing
v1/v2 packets remain readable, but older clients must upgrade to decode v3.
Receiving stations learn both the normal origin and the sender's solo scores,
without treating third-party rumors as the sender's own results.
