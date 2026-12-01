# Ragtime + Radio Arcade UI/UX field review — November 30, 2026

## Test setup and evidence

- Two real wxWidgets Ragtime applications (N0AAA / N0BBB) on isolated fake air, no RF hardware.
- Native plugin tabs plus separate full-game Qt window in virtual display `:3059`.
- Real-app screenshot captures inspected for station A's Open Word Tiles match and station B's Radio Arcade lobby.
- An earlier clean two-station API exercise passed ready → invite → accept → move → matching board.
- Current Ragtime-related Python suite: `PYTHONPATH=../ragtime/plugins/python:. .venv/bin/python -m unittest discover -s tests -p 'test_ragtime*.py' -q` → **59 tests, OK**.
- These results do not establish a complete click-through pass on both chat invitation cards; a real UI interaction pass remains necessary.

## Screenshot-based findings

1. **High: table discoverability and truncation.** The narrow Ragtime sidebar renders `ACCEPT INVITE · Open W…` and multiple indistinguishable `YOUR TURN · Tic-tac-toe…` entries. Text truncation hides the opponent/match ID that disambiguates concurrent games. Provide a compact primary status and opponent/match ID in the visible row; put the complete title in details/tooltip. Avoid packing status + game title + match ID into one narrow column.
2. **High: invitation action visibility.** `Accept invitation` is located below the table selection and summary. A user accustomed to Ragtime should be able to accept from an inline chat card or the highlighted invitation without first discovering a separate lobby workflow. Validate button behavior against real Ragtime card-click events and stale cards.
3. **High: no accidental departure from Ragtime.** Native table tabs appropriately show `Waiting for N0BBB` and distinguish a non-native title such as Open Word Tiles. Ensure `Open full game` is explicit, optional, and never steals focus merely because an invitation or turn arrives.
4. **Medium: layout hierarchy.** Arcade's dark canvas has a strong identity but is squeezed between Ragtime navigation, the globe, the bottom Arcade strip, and a very narrow side panel. Make the primary game/invitation action obvious at normal 1280×800 and smaller viewports; reduce low-value persistent chrome.
5. **Medium: status language.** Distinguish `invitation sent`, `awaiting acceptance`, `waiting for opponent`, `your turn`, `move queued`, `move confirmed`, and `link unavailable`. Do not equate queued RF traffic with delivery. Keep visible status consistent among the lobby row, table banner, and updated chat card.
6. **Medium: first-time education.** On a fresh profile, use one succinct action-oriented empty state: choose a game, enter a friend's callsign, they accept in Ragtime; label `Play here` versus `Full app` in the game library. Do not require a standalone Radio Arcade install for simple games.
7. **Medium: accessibility and readability.** Validate keyboard navigation between Ragtime chat/card actions and native tabs, focus return after dialogs, clear hover/focus affordances, and font sizes/contrast in the canvas at smaller dimensions. The 850×535 screenshot shows a visibly dense sidebar; verify at full-resolution on a shared desktop.

## Acceptance scenarios

- Fresh install: user finds Radio Arcade, picks Tic-tac-toe, enters partner callsign, and sends invitation without external app launch.
- Already chatting: callsign context menu → invite → partner's conversation gets one actionable, clearly named card; acceptance opens the correct match.
- Idle return: turn alert updates the same card rather than spamming duplicates; user clicks it, makes a move, and returns to regular Ragtime conversation.
- Two simultaneous matches against the same station: every row, tab and card exposes consistent short match ID; no accidental acceptance or opening of the wrong match.
- Lost/late radio traffic: queued/sent/received/accepted are not conflated, and retry does not produce multiple invitations.
- Complex title: invitation and overview remain within Ragtime; deliberate `Open full game` action launches specialized UI.
- Small window, light theme, keyboard-only: no clipping, unreadable text or inaccessible critical actions.

## Scope

Keep changes inside the Radio Arcade plugin and its mirrored bundle. Ragtime's merged card API is the integration boundary; do not fork or modify Ragtime for these polish changes. Preserve unrelated dirty work, and do not transmit RF during verification.

## Branded canvas action implementation (November 30, 2026)

- Added reusable mint primary/violet secondary action drawing, hover/pressed and
  keyboard focus feedback, and activation on mouse release inside its hitbox.
- Placed **New game** in the lobby header and elevated incoming invitation/your-turn
  actions above the game catalog, including a narrow-tab layout.
- Added **Accept invitation**, **Start game**, **Invite another**, and
  **Open full game** in the relevant game canvas; requests are revalidated against
  authoritative session state before acting.
- Consolidated native button duplicates into Ragtime's **Actions**, **Table actions**,
  and **More** menus to retain keyboard/screen-reader access and support older workflows.
- Verified a real XTEST mouse click on B's styled lobby **Accept invitation** button: B
  opened the matching game and both hosts subsequently reached `active`. The fake-air
  backend carried the protocol exchange; no RF was transmitted.
- `unittest` Ragtime integration/packaging suite: **62 tests passed**.
- Live shared visual test: two isolated stations N0UXA/N0UXB, display :3409,
  noVNC on LAN an isolated LAN noVNC test endpoint, with no hardware mounts.

The source changes remain uncommitted while other integration work on main is active.

## Inline card callsign hierarchy (November 30, 2026)

- Redesigned the 320×122 Ragtime chat image to place the **other station's
  callsign** on a dedicated, bold 18-unit line beneath the game name. The
  match ID remains visible in a muted 10-unit badge to the right; the state
  (e.g. **GAME INVITATION** or **YOUR TURN**) sits beneath both.
- Distinguish **INVITED BY**, **INVITED STATION**, **OPPONENT**, and
  **OTHER STATIONS**, with a compact `+N` indicator for multiplayer tables.
- Put the opponent in card plain text where not already mentioned, for
  accessibility and chat readers that skip images. The match ID stays in
  both the text and image for simultaneous matches against one station.
- The card's `call` link never points to our own callsign for a multiplayer
  game merely because we're the coordinator.
- Verified the received Tic-tac-toe invitation in the real Ragtime Broadcast
  view for N0UXB: N0UXA visibly appears above `MATCH #6ABF`.
- 62 Ragtime-related tests pass, including font-size hierarchy and both
  sides of active game cards. No Ragtime source changes or RF activity.
- Separate live comparison desktop: a separate isolated LAN noVNC comparison endpoint (two fake-air
  Ragtime stations, Broadcast chat currently selected on the receiver).
