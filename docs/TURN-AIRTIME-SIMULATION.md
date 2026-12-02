# Radio Arcade short-turn airtime simulation — December 2, 2026

This is a transmit-free, in-memory simulation using the actual session engine, action validation, commits, acknowledgments and peer state convergence. No modem, SDR, radio or RF transmitters were used.

Reproduce:

    PYTHONPATH=. python3 scripts/simulate_game_turn_airtime.py --effective-bps 300 --think-seconds 20 --max-actions 120
    PYTHONPATH=integrations/ragtime:. python3 -m unittest tests.test_turn_airtime -q

## Protocol findings

- The full initial START includes state once. A two-player Hold'em initial snapshot is 77 state bytes and 89 compact App bytes.
- Every player decision is an independent ACTION (guest to coordinator) and/or COMMIT (coordinator back to stations). Each peer deterministically applies only the committed action. There is no full state snapshot every turn.
- Poker betting, the next-hand command, UNO normal play or draw are one-byte actions. UNO Wild uses two bytes. World Conquest battles use five bytes.
- Previously a two-player guest move transmitted ACTION, COMMIT, ACK(COMMIT), and a redundant ACK(ACTION). Because COMMIT is authoritative and clears the ACTION outbox, the additional ACK(ACTION) was removed. Each guest turn now has three application bursts rather than four.
- If the guest repeats exactly the most recently committed ACTION because COMMIT was missed, the coordinator retransmits the compact COMMIT rather than immediately issuing a large snapshot. Mismatched or older stale ACTIONs still receive snapshot-based recovery.
- These are application-level protocol changes, not Ragtime or Data2G changes. There are no new on-wire record types and no game ID changes.

## Exact simulated App byte counts (no retries)

These numbers assume Ragtime broadcast-mode short-wire coding is selected and permitted by its App room limit. The Radio Arcade v6 canonical representation is larger. All opening/setup exchanges are excluded from interactive totals.

| Game | Committed decisions | Before bursts | After bursts | Before compact bytes | After compact bytes | Longest burst |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Texas Hold'em (two stations, 5 hands) | 45 | 132 | 111 | 1,893 | 1,599 | 15 B |
| Omaha (two stations, 5 hands) | 45 | 132 | 111 | 1,893 | 1,599 | 15 B |
| Five-card Draw (two stations, 5 hands) | 34 | 98 | 83 | 1,406 | 1,196 | 15 B |
| UNO (two stations, full game) | 18 | 54 | 45 | 778 | 652 | 16 B |
| UNO (four stations, full game) | 31 | 53 | 53 | 1,056 | 1,056 | 25 B |
| World Conquest (two stations, 120 decisions) | 120 | 360 | 300 | 5,385 | 4,545 | 19 B |

The five-hand poker and UNO simulations completed and agreed on exact final state across all stations. Every individual simulated action committed without a full-state SNAPSHOT. World Conquest is a 120-decision sample, not a completed game.

With an illustrative 300 effective application bits/second, 15 bytes represents 0.40 seconds of payload-only transmission, while a guest turn's three bursts (14 + 15 + 14 bytes) represent 1.15 seconds in aggregate. At 100 effective bits/second, those three bursts represent 3.44 seconds of payload-only airtime. A 20-second hypothetical thinking gap between decisions disperses this traffic over play. These are NOT 100- or 300-baud FSK measurements.

The two-player Hold'em trial eliminated 21 bursts and 294 compact bytes (15.5%). It did not change the number of decisions, rule logic, or state history.

## Limits and next measurement

These numbers exclude Ragtime/Data2G record framing, FEC, interleaving, pilots, preambles, TX key-up, automatic retries, mode changes, queue/budget holds, and regulatory station identification. The effective payload rate is NOT the nominal FSK baud rate. On an actual link these overheads can dominate.

The application already sends independently committed, short-turn deltas, separated naturally by the operator's decision time. Remaining apparent slowness may come from the FSK modem and Ragtime airtime scheduler. For a real-world estimate, collect queued/started/finished timestamps with a known modem/radio mode in a controlled setup; do not treat these byte-count simulations as measured on-air time.
