# World Conquest vs. Hasbro's 1993 classic Risk rules

Reviewed 2026-12-02. Reference: https://www.hasbro.com/common/instruct/risk.pdf
(16-page Parker Brothers booklet; classic World Domination pages 5–10,
2-player variation pages 11–12, optional expert rules pages 15–16).
Implementation reviewed: `radio_arcade/games/world_conquest.py`,
`radio_arcade/games/world_geo.py`, v2 engine and web/native clients on
`feature/world-conquest-step-actions`.

## Rules comparison

| Rule | Linked Hasbro booklet | Radio Arcade | Evaluation |
| --- | --- | --- | --- |
| Map | 42 regions / 6 continents | 42 named regions, 6 continents, local-only geography and cross-map adjacency | Aligned |
| Reinforcements | `max(3, floor(owned/3)) + continent bonuses` | Same in `_bonus()` (5,2,5,3,7,2) | Aligned |
| Turn phases | Reinforce, optionally attack, once fortify | Same, phase-validated by engine | Aligned |
| Dice | Attacker up to 3, defender up to 2, sorted pairwise; defender wins ties | Same algorithm; defender automatically uses maximum dice; full fight or one round | Core aligned; defender has no dice choice |
| Setup, 3–6 players | Claim unowned territories in player order, then individually place a 35/30/25/20 starting-army supply | Seeded shuffled territory ownership, each player territory starts at 3; leftover neutrals for 4/5 players | Major variant |
| Setup, 2 players | 14 territories each plus 14 neutral; 40 armies for each of three factions, with further sequential placement | Same territory split; 3 armies for each human territory, 2 per neutral | Major variant |
| Card rewards | At most one card at end of any turn capturing territory | No Risk cards | Missing |
| Matching sets | Trade any 3 same design, one each, or with wild. 4/6/8/10/12/15, then +5 per successive trade; forced trade at 5–6 cards at turn start, +2 bonus on a matching owned territory | No hand, draw/trade, escalating awards or mandatory trade | Major balance difference |
| Attack constraints | Adjacent enemies; leave at least one soldier behind | Same adjacency and available-army checks | Mostly aligned |
| Occupy conquered territory | Move at least as many armies as dice rolled in *final* victorious battle | `_capture()` permits 1 army even when final attacker rolled 2–3, and takes `min(occupy, available)` | Bug relative to official rules |
| Eliminating opponent | Take opponent's Risk cards (may require immediate trades) | Eliminated seat skipped in turn order; no card transfer | Only skipping is relevant without cards |
| Fortify | One adjacent friendly-to-friendly troop move per turn | One move across any owned connected path (`_owned_path()`) | Hasbro *expert* option, not default |
| Victory, 3–6 players | Control all 42 territories | Control all 42 territories | Aligned (though 4/5-player neutral starting pockets change pacing) |
| Victory, 2 players | Eliminate the human opponent; surviving neutrals are irrelevant | Must capture all 42, including remaining neutrals | Rules bug/variant |
| Secret mission / Capital Risk | Separate optional modes | Not implemented | Optional, not baseline |

The radio-specific improvements are deliberate and valuable: map geometry is
never transmitted; map ownership reconstructs deterministically from a seed;
battle dice are derived from synchronized state; v2 can send one reinforcement
allocation or one dice round at a time rather than broadcasting a large state.
Keep those transport optimizations when adding rules fidelity.

## Suggested order of work

1. **Fix occupation minimum and enforce effective attack dice**, including
   last-roll bookkeeping and the source's one-army floor. This needs an agreed
   protocol/rules version or explicit compatible mode; silently changing v2's
   interpretation would desynchronize an existing on-air match.
2. **Fix 2-player win criteria** to recognize elimination of the other human
   participant even if passive neutrals remain. Again, negotiate rules first.
3. **Add an explicit setup choice**: existing "Quick seeded start" versus
   "Classic deployment". For classic, represent territory claiming and
   initial troop distribution compactly as incremental actions. Include
   correct total army budgets for player count.
4. **Add cards/sets** only if full Classic mode is desired; card draws can be
   deterministic from shared RNG, but ownership and hand secrecy should be
   explicitly designed for public ham-radio broadcasts.
5. **Expose fortification option**: strict adjacent move (classic default) or
   connected-path fortification (existing expert-style behavior).
6. **Expose defender dice choice** only if desired; automatic maximum is a
   sensible air-efficient default but differs from the printed rule.

**Recommendation:** keep existing World Conquest game ID 17 and v1/v2 states
playable. Do not rewrite their active rules in place. Either introduce a new
ruleset identifier in a negotiated start (with feature gates for older
receivers), or register a separately named classic-rules game. The current
quick-start mode is useful as its own variant.

## Web/native UI parity check

Both clients operate on the *same view model and action payloads*. The web
map and desktop map support selection, local planning, deterministic battle
turns, and the 3-stage turn flow. Some presentation choices differ by toolkit:
web uses SVG polygons and a separate world legend, native uses a Qt map and
its shared scoreboard. At review the desktop had a 7px idle progress bar, and
its high-scores shortcut only in the Games pane; both were easily missed when
using a short-window Table tab or Focus mode. The native UI has now received:

- A persistent top-bar Scores shortcut, available in normal and compact views.
- An obvious 13px transmission-state track (indeterminate for queues, no made-up
  on-air percentage) with a visible idle/disabled track.
- Both territory count and total armies for each World Conquest player in the
  expanded and compact scoreboard, matching the web world's scores/legend.
- Dedicated UI regression coverage in `tests/test_desktop.py` at 1320, 780,
  and 390px, checking real Qt widget visibility and indeterminate TX status.

Note: the *standalone* practice web service on port 8766 has its own game state.
Ragtime's native plugin uses Ragtime's engine and KISS fake-air bench. They are
separate test contexts, not two frontends viewing the same session.
