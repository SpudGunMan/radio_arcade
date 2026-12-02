# World Conquest Classic seeded + Arcade Points best-run scoring

Implemented on `feature/world-conquest-step-actions`, 2026-12-02.
Reference: [Hasbro Risk classic rulebook](https://www.hasbro.com/common/instruct/risk.pdf).

## World Conquest rulesets

- **Quick Conquest** is the existing v2 state, with no rules changes or new
  interoperability requirement. The original compact single-allocation,
  incremental reinforcement, one-roll and resolve-whole-battle actions all
  retain their exact meaning. Old v1 snapshots still decode.
- **Classic seeded** is opt-in game-state version **3**. It retains the same
  game ID (17), 42 territories, deterministic dice, and compact `FB 04` seeded
  START, with new option **14**. Direct two-player START remains **17 bytes**
  before transport framing; v3 snapshots encode in **72–96 bytes** depending
  on player count. The additional bytes are stored/synchronized state, not
  transmitted on every action.
- Setup uses **correct classic army budgets**: 40 per human +40 neutral for 2
  players (14 territories each and 14 neutrals), 35 per player for 3, 30 for 4,
  25 for 5, and 20 for 6. Assignment is reproducible from a shared seed rather
  than requiring dozens of RF claiming/setup packets. **It is not the original
  manual claiming/deployment draft**, deliberately sacrificing that setup
  choice to preserve compactness and a playable starting board.
- Attacker dice and defender dice remain deterministic and publicly
  reproducible. v3 requires selecting an attack dice count actually available
  to the attacker; occupation of a conquered territory must move at least the
  number of dice rolled in the final victorious exchange. `occupy=0` moves
  all remaining armies. Two-player victory now eliminates the other *human*
  player without requiring neutral territory conquest. This behavior applies
  only to v3: older games stay compatible.
- In v3 each player can draw **one Risk card after a turn in which they
  captured any territory**. The seeded 42-territory-plus-two-wild deck is
  deterministic; every node reproduces hands, card draws and exchanges.
  The `13` hexadecimal trade action plus 3 card IDs fits **4 bytes**. Trades
  accept three equal symbols, one each, or wild substitutions. Values rise
  4/6/8/10/12/15/20/25/...; a matching traded owned territory grants +2
  armies. Holding 5+ cards requires trade before normal reinforcement.
  Eliminated players' cards transfer to the victor. As with Poker, hand
  information is **public over amateur radio**, even if the UI hides cards.
- v3 fortification is **adjacent friendly-to-friendly** (classic default);
  quick v1/v2 retains connected-path movement (expert-style variant).

### Remaining intentional deviations

The first setup is a shared-seed random deployment, not alternating manual
claiming or chosen unit placement. Defense automatically rolls its maximum
available dice, instead of offering defender choice. Immediate mandatory card
trading after acquiring an exceptionally large hand by eliminating another
player remains deferred; the mandatory trade is enforced before reinforcement.
The dedicated Secret Mission and Capital Risk formats are not implemented.
An old client needs this updated ruleset to join a v3 game; do not mix old
firmware/client builds in one match. These are differences from the Hasbro
booklet, not hidden compatibility behavior.

## Arcade Performance: a reason to replay

Previous points were cumulative career XP: win +1,000 / draw +400 / loss +100.
That rewards playing many times more than playing well. They are retained as
**Legacy career** rather than rewritten.

New **Arcade Performance** records a personal best for every game type on a
comparable 0–1,000 point scale. It does not add the score of multiple runs:

1. **Outcome**: win 500, draw 240, loss 80 (forfeit 0 base). A win matters most.
2. **Pace**: up to 250, weighted by the game's target action count and actual
   committed moves. Winners get the full calculated amount, draws half,
   losses zero. `pace = round(250 × target / (target + effort))`, so a win in
   fewer moves earns more. A World Conquest game's `effort` is the maximum of
   its round count and ceiling(committed actions / 8). This prevents gaming
   the pace bonus by making dozens of one-army broadcasts in the same turn.
3. **Technique**: up to 250 for finishing with meaningful board objectives.
   World Conquest measures territories controlled (55% of technique), owned
   continents (25%), and remaining army strength (20%, diminishing returns).
   Other numeric-score games measure the share of total player points;
   Scorched Earth also measures surviving tank HP. Games without reliable
   objective metrics use a **100-point baseline** rather than fabricated
   performance. Draws receive half the technique contribution; losses one
   quarter. A completed loss still scores >0.

The metrics are deterministic from finished public game state, meaning two
stations who heard the same complete game compute identical scores. **No
elapsed wall-clock time** enters the formula: Data2G queues, HF fading and
between-move operator delays must not change a player's record. The formula
encourages fewer committed actions and more effective decisions.

Leaderboard rows show score, game, owner, source provenance (`witnessed` or
`heard claim`) and local breakdown when available. Each personal best is
persisted by `(callsign, game ID)`; each individual match result is separately
saved by `(session, player)` to prevent double counting. Legacy totals retain
their original database and remain labeled distinctly.

### Compact gossip compatibility

The `SCORE_GOSSIP` packet keeps its small v1 wire layout and no ACK. The first
payload byte is a **format version**: `1` means cumulative career total,
`2` means a personal best 0–1,000. Both carry up to four `{game ID, u24 score}`
entries (19 bytes for four of the sender's own scores), or three forwarded
entries. v1 readers remain able to read v1; updated readers decode both. A
format-2 card never inflates or overwrites format-1 career totals, and vice
versa. Gossip is unverified by design and never carries an opponent roster,
match log, metrics or identity-proof metadata. Same cancellation/idle rules.

## Verification

- Classic deterministic 2–6 player seed, budget and 72–96 byte state roundtrip.
- 17-byte directed seeded START reconstructs identical state.
- v3 occupation minimum, neutral two-player victory, card reward/trading,
  classic adjacency, existing v2 action semantics unchanged.
- Two independently simulated stations converge after Classic START and
  incremental reinforcement.
- Per-match performance rewards fewer actions, more objectives, and cannot be
  farmed by simply repeating games. Persistent migrations and legacy scores
  coexist without conflation; both gossip versions decode.
- Qt WebEngine creates a Classic game through the real browser dialog.
