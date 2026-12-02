# Solo Game Challenges — your best vs best heard

The Radio Arcade scoreboard displays **two independent, callsign-attributed
best scores** per single-player game. This makes solo games a word-of-mouth
challenge, without pretending the community leaderboard is authenticated.

For each game:

- **Your best · AG7SU: 650 / 1,000** — highest locally completed run
  attributed to the current station. An unfinished or lower repeat run does
  not replace it.
- **Best heard · N0AAA: 850 / 1,000** — highest score belonging to a
  **different station**, received through gossip (or otherwise witnessed
  locally). The claiming callsign is always shown. Do not attribute a relayed
  claim to the relay, or to the viewing station.
- **201 more points to beat N0AAA** — a meaningful target, with explicit
  messages for ties, already-leading stations, and the maximum 1,000 points.

Both entries stay visible even when there is no score: your callsign appears
with “not played,” and an unheard challenger appears as “no other station
heard.” The two entries are not collapsed into an all-or-none winner score.

The same per-game grouping is available on Ragtime's High Scores sidebar and
canvas, in the Globus Geography quiz, in the native Qt scores dialog, and in
the browser scores dialog. The browser snapshot includes `solo_challenges`
and the existing read-only `GET /api/leaderboard` endpoint exposes the same
array alongside legacy `scores`.

The store provides `arcade_solo_challenges(viewer_callsign, solo_game_ids=...)`
and the service provides `arcade_solo_challenges()`. Known solo IDs come from
single-player registry entries plus Globus Geography (game 19); new solo IDs
are also recognized from local completed-run metadata **before** grouping
heard claims. The result is an array of:

```json
{"game_id":19,"player":"AG7SU",
 "personal_best":{"player":"AG7SU","score":650,"source":"witnessed","metrics":{}},
 "heard_best":{"player":"N0AAA","score":850,"source":"gossip","metrics":{}},
 "points_to_beat":201}
```

This is a **local scoreboard/read-only display change**. It does not change
the 0–1,000 scoring, best-run persistence, score-gossip v3 postcard format,
transmission eligibility, or radio airtime. Gossip claims remain unverified;
no authentication or tamper resistance is implied. The server retains the
full existing leaderboard for multiplayer and backward-compatible clients;
only the UI avoids repeating solo entries already grouped as challenges.

Tests cover empty, missing, tied, maximum, lower-rerun and ahead-of-target
cases; many heard callsigns; future solo games; read-only web endpoints; and
actual Ragtime and browser renderers without RF traffic.
