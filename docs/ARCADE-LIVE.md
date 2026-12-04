# Arcade Live: tournament infrastructure

The receive-side engine is shared by the standalone desktop and Ragtime plugin.
A player needs only the displayed eight-digit round code and an A–D choice.
All submissions use the existing one-way live packet; there are no new framing
formats, acknowledgments, or host game transmissions. A host dedicated to
receive-only operation should disable station TX.

## Host modes

- Fixed: repeat one selected game until the optional event deadline.
- Party: play a game, reveal scores, vote for the next game, reveal results,
  optionally vote for the next band, then repeat.
- Manual: reveal or let the deadline close a round, then choose the next game
  and band explicitly. No automatic advance. Suitable for a voice net.

The event duration, round duration, available band choices and mode are
persisted. Votes are separate A–D rounds, first valid submission per callsign
per round. No scores are awarded for votes. Ties retain the current selection
when possible, otherwise the first tied displayed option wins. In the first
implementation every game round is followed by a party ballot.

## Game interface and scoring

GAMES maps stable game keys to a title, round generator and winner evaluator.
Trivia shuffles four options; Minority Rules rewards the least popular
nonempty choice(s) unless all occupied choices tie or only one is occupied.
Correct/winning submissions earn 100 points. The event and all-time tables
combine points from all games. Game answers, counts and winners are not published until reveal.
Intermission ballots publish aggregate vote counts and current leaders live;
individual ballot selections remain private in the UI. Existing trivia data is migrated in place.

## Remaining integration

- The band selection is host state, not a command to the SDR rotator yet.
  Receiver availability, actual frequency changes and receiver-rotation
  coverage must be connected to the stream controller.
- Receiver provenance must come from the trusted receiving side, not from the
  player's answer packet. The host now records deduplicated receptions and
  emits New SDR, New band, and additional SDR this round achievements when
  the local ingress supplies receiver_context with id and band. The stream
  rotator must still supply that context; diversity points are not awarded yet.
- Both host interfaces show a large phase countdown, animated ballot bars,
  current leaders, new-vote emphasis and queued achievement notices. A dedicated
  full-screen broadcast layout, dramatic reveals, leaderboard transitions,
  SDR-switch countdown and receiver map remain planned.
- Separate game and band ballots deliberately keep old A–D clients working.
  Longer free-text or numerical answers need a separately versioned extension.

The live-game tests use a controllable clock and temporary database to exercise
rotation, ballots, scoring, restart persistence, expiration and migration
without RF.

## 16:9 broadcast board

Open **Live Games → Broadcast View** from standalone Radio Arcade, or run the
read-only viewer against a locally hosted live event:

```sh
python3 -m radio_arcade.live_broadcast --db /path/to/radio-arcade.sqlite3.live.sqlite3
```

The default database is the host's normal `RADIO_ARCADE_HOME` location. Press
F11 for fullscreen and Esc to close. To exercise animations without RF,
SQLite files or an SDR, run:

```sh
python3 -m radio_arcade.live_broadcast --demo --windowed
```

The banner **DEMO** is always visible in this mode. The viewer never sends,
changes rounds, tunes SDRs, or starts an internet broadcast. It reads the
host's persisted game results. The screen has the tournament leaderboard,
answer/ballot choices, animated vote bars, recipient achievements and a large
phase deadline. The receiver field reads a local status file (default
`/run/radio/tuning-status.json`); the next-switch time is displayed as
*planned*, and **no ETA is shown** unless the rotator supplied one.

Receiver-achievement attribution is an explicit host opt-in:

```sh
RADIO_ARCADE_RECEIVER_STATUS_FILE=/run/radio/tuning-status.json
```

Only a valid local `kiwi_requested` visit with a receiver ID, valid band and
future planned handoff can be attached to a received player packet. No player
can claim an SDR by sending data. Any other receiver state records the player
answer but cannot earn an SDR achievement. The host does not create points
for extra SDR hits. A single answer received through several SDRs is counted
once, while trusted receiver observations may create separate achievements.
This is local reported receiver context, not proof of RF coverage or a
transmitter's physical location.

### Isolated no-RF preview container

The two-station Ragtime fake-air test remains at port `6092`. An independent,
optional 1600x900 noVNC preview of the Arcade Live broadcast board uses port
`6093` and synthetic votes (always labeled DEMO). It never starts a modem,
SDR, encoder or external broadcast:

```sh
RAGTIME_TEST_SOURCE=/storage5/dev/ragtime-arcade-test-20261204 \
  docker compose -f compose.ragtime-test.yaml --profile live-preview up -d live-preview
```

Open `http://10.168.1.109:6093/vnc.html`. The preview is a distinct window
and does not change the real two-window test container.
