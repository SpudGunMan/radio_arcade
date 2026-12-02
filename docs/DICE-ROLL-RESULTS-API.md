# Standard dice results for Radio Arcade games

Implemented 2026-12-02 for World Conquest and future dice games.

## User experience

The latest **confirmed** dice result appears above the board in Web and Qt,
at the top of the terminal board, and in Ragtime's native Overview pane.
It shows the dice rolled by each side, each comparison, army losses, and a
summary including any conquest. Web offers expandable recent history, Qt
has a history dialog, and Ragtime offers full details in its Moves pane.

The record is derived locally from public committed actions and adjacent
saved before/after snapshots. The game engine replays the same seeded RNG and
only publishes its result if the final state matches the confirmed snapshot.
There is no additional radio traffic, and v1/v2/Classic v3 Conquest retain
exactly the same state formats, dice algorithms, and action packet lengths.
If a late-joining station is missing the pre-roll snapshot, it does not
invent a result.

## Game integration contract

A game with dice may optionally define:

```python
def dice_events(self, before, after, players, actor, action):
    # Return None for actions without a dice result.
    return {
        "title": "Skill check",
        "summary": "Success",
        "total_rounds": 1,
        "rounds": [{
            "groups": [{"label": "Player", "sides": 20, "values": [13]}],
            "comparisons": [],
            "losses": {"attacker": 0, "defender": 0},
        }],
    }
```

The shared adapter `radio_arcade.dice_events.recent_dice_events` calls the
optional hook against confirmed state snapshots, validates bounded dice
groups and outcomes, and attaches the game key, actor and revision. The
standard `session()` keys are `last_dice` and `dice_history` (four most recent
known dice actions). The UI accepts groups of d2 through d100, including d6,
d8, d10, d12 and d20. Comparison winners are `attacker`, `defender` or `tie`.
The latest ten dice rounds of a single full-battle action are kept for UI,
with the actual total round count and total casualties in its summary.

The deterministic replay is cached locally (bounded to 256 entries) to make
idle UI refresh inexpensive; unhashable custom games can replay uncached.
No new `Game` interface method is mandatory. Unknown games continue working.

## Validation

`tests/test_dice_events.py` covers exact Conquest dice and casualties,
Quick/Classic, full-battle truncation, a future d20 implementation, missing
or conflicting snapshots, two stations receiving the same record, and no
extra packets on UI reads. WebEngine and Ragtime tests cover actual
cross-game display and expandable history.
