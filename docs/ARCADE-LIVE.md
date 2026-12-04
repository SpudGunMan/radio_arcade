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
combine points from all games. Answers, counts and winners are not published
until reveal. Existing trivia data is migrated in place.

## Remaining integration

- The band selection is host state, not a command to the SDR rotator yet.
  Receiver availability, actual frequency changes and receiver-rotation
  coverage must be connected to the stream controller.
- Receiver provenance must come from the trusted receiving side, not from the
  player's answer packet. Add capped diversity bonuses only after this exists.
- The current host canvas and desktop view show mode, band, round code, choices,
  revealed counts and scoreboards. A dedicated full-screen broadcast layout,
  animated reveals, leaderboard transitions and receiver map remain planned.
- Separate game and band ballots deliberately keep old A–D clients working.
  Longer free-text or numerical answers need a separately versioned extension.

The live-game tests use a controllable clock and temporary database to exercise
rotation, ballots, scoring, restart persistence, expiration and migration
without RF.
