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
