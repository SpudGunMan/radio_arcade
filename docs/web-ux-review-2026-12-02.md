# Browser game room UX pass — 2026-12-02

Scope: Radio Arcade web frontend on `feature/world-conquest-step-actions` (desktop, tablet, small browser viewport, practice UI, naval game interaction). No radio protocol or game-state changes.

## Confirmed issues and fixes

- **Sea Warfare / Battleship 10×10 grid grows after placing a ship:** The 100 ordinary water buttons were CSS Grid *auto-placed*, while ship art and markers had explicitly occupied grid coordinates. The browser's grid auto-placement algorithm skipped those occupied coordinates and flowed ordinary water buttons into additional implicit rows. All 100 base water cells are now assigned explicit coordinates; fleet sprites, hits, mines and decoys overlay them. Test placement and deployed layouts for both naval variants, assert exactly 100 squares, 10 rows and 10 columns.
- **Header controls unreachable on phones:** At 390px the original top bar produced ~551px of document width and moved Scores, Notifications and Settings off-screen. Two-row compact header now fits 320, 360, 390, 520 and 768px, with live header-height anchoring for the mobile navigation and notification tray.
- **Too much chrome above the board:** Added persistent per-callsign **Board first / Show details** toggle for an active table. Reduces arena heading, scoreboard, padding and subtitle without resizing the browser. Preserves turn status and table menu.
- **UI interruption from periodic polling:** If a refresh overlaps a user action, queue the next refresh instead of ignoring it. Keep the Table menu open if controls are regenerated; avoid rebuilding the notifications tray and leaderboard when their contents have not changed, preserving scroll/focus and reducing DOM churn.
- **Naval setup hard to recover from:** Sea Warfare now provides local undo and clear, rotation remembering, positional grid previews and a waiting state when moves cannot be submitted. Skipping an optional device cannot submit while the transport is unavailable. No new RF transmissions before fleet deployment.
- **Small-screen accessibility:** Accessible dialog headings, notification expanded/close semantics, Escape and outside-click dismissal, clear keyboard focus indicator, grid cell labels.

## Validation

Real HTML/CSS/JavaScript tests via headless Qt WebEngine (software mode):

- `tests/test_web_naval_grid.py`: four browser tests (Sea Warfare first ship; undo/rotate; classic first ship; deployed six-ship fleet).
- `tests/test_web_responsive.py`: three browser tests (320/360/390/520/768px toolbar/dialog/scoreboard, first-time practice creation and game turn, board-density persistence).
- Existing layout/onboarding/discovery and World Conquest UI suites pass.
- `node --check radio_arcade/web_assets/app.js`; plugin package sync check; `git diff --check`.

Five existing practice-service `test_web.py` assertions still fail on the earlier branch baseline (Connect Four plugin-view action, forfeit winner, word placement validation, and two Scorched Earth prediction/power assertions). They are not resolved by this UI change. The installed Firefox/Chromium Snap launchers are blocked by host confinement, so direct Firefox-on-Ubuntu visual verification is still appropriate; the root grid-placement behavior is standards-based and the fix was verified with a browser engine.
