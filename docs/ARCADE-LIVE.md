# Arcade Live: tournament infrastructure

The receive-side engine is shared by the standalone desktop and Ragtime plugin.
A player needs only the displayed four-hex game code and an A–D choice.
All submissions use the existing one-way live packet; there are no new framing
formats, acknowledgments, or host game transmissions. A host dedicated to
receive-only operation should disable station TX.

## Round pacing presets (standalone + Ragtime plugin)

| Host preset | Answer/window per question | Game/band voting window | Reveal/transition | Suggested use |
|---|---:|---:|---:|---|
| **Local Sprint** (`local`) | **3 min** | **1 min** | **15 sec** | One SDR, players present and able to respond immediately |
| **Regional Relay** (`regional`) | **30 min** | **8 min** | **60 sec** | A stream rotating across regional SDRs, giving remote stations time to reach a useful receiver |
| **Global Daily** (`global`) | **24 hours (1440 min)** | **20 min** | **90 sec** | A long-running stream, geographically dispersed players, and different time zones |

**A 24-hour Global Daily game is a 24-hour question/answer window**, not a
24-hour cap on the tournament. The 20-minute game vote (and optional band vote)
plus their reveals happen **after** that window, so one full party cycle is
longer than exactly one calendar day. You can optionally configure a separate
total event duration; leaving it blank/zero means the tournament continues.
Setting the total event duration to 24 hours will end the event at 24 hours,
and therefore will **not** provide a subsequent game/band vote in the same
24-hour event. Neither preset automatically pauses/synchronizes the game to
local time zones or overnight SDR schedules.

Choose a preset in **Host event**, then optionally override answer minutes,
ballot minutes and reveal seconds. Standalone Radio Arcade provides one setup
panel with editable timing controls; Ragtime's native dialog has the same
preset selector and blank override fields. Defaults selected in the UI are
Regional Relay, appropriate for the multi-SDR stream. Existing callers that
do not select a preset retain the older 60-minute answer, 10-minute vote and
90-second reveal timing. The host stores effective durations and the selected
preset in SQLite, and recovers both after restart. No wire format changes.

The presets are **guidelines, not guarantees of SDR coverage**. Measure the
longest actual full cycle of available receiver visits, including tuning gaps,
and make both answer and voting windows **longer** than that cycle when all
participants need a chance to reach an accessible SDR. For example, Regional
Relay's 8-minute vote is too short for a 15-minute receiver cycle; edit the
vote to at least 16 minutes plus a margin. Selecting a winning band changes
host game state, but **does not itself retune the external SDR rotator**.

Host-mode behavior is unchanged: fixed-game mode repeats the selected game;
party mode cycles through game and optional band ballots; net-controller mode
waits for the operator to advance. All deadlines are enforced using the
existing receive-only host clock. An answer received by several SDRs is still
counted once per callsign and round, with optional coverage achievements.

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

Open `http://10.168.1.109:6093/vnc.html`. The preview is an independent
full-screen 16:9 Qt broadcast display. Press F11 to toggle fullscreen and
Escape to close (restart only the optional `live-preview` service to reopen).
The preview does not change the two-station fake-air Ragtime test container.
The presentation uses measured text wrapping, distinct countdown/game-code
cards, spacious voting rows with animated progress, a live leaderboard and
achievement alerts. The 4-hex code is never painted over the clock; both fit
at stream resolution and in the smaller 960x540 window test.

## Return-path / client-discovery design

The RF answer path intentionally remains **one Radio Arcade App 1 submission**
containing the round code and A–D. The host's mode, game choice, band vote,
leaderboard and next-round instructions are *presentation and discovery data*,
not part of the tiny answer format. Most importantly, the game host may be a
strictly **receive-only** station.

`radio_arcade.live_cues.public_cue(snapshot)` now produces a versioned,
public-safe `radio-arcade.live-cue.v1` object with the current `client_tab`,
activity, game, options, 4-character typed game code, deadline and optional
winner information **only after reveal**. It deliberately omits private
submissions and unrevealed results. This is a local, pure function, not an
operational Internet endpoint or on-air announcement.

We can later deliver the same cue through optional transports without
changing the on-air packet format:

1. **Stream overlay / voice net:** display or read the short code, game and
   “Radio Arcade → Live Games” instruction. Fully offline clients can enter
   the code manually and choose A–D.
2. **Opt-in read-only HTTPS/SSE companion:** clients follow a selected event
   URL, receive a compact cue on game/round/SDR changes, and display a
   one-click `Open Live Games` notification. A QR code or shareable stream
   link could simplify first-time joining. Clients must not auto-transmit or
   submit private results over this channel. No service is implemented yet.
3. **Optional authorized RF coordinator:** a separate TX-capable operator
   could periodically announce the event/round cue on an agreed channel,
   subject to channel budget and operator control. Never silently transmit
   from the receive-only host or the stream SDR.

A future game can map `client_tab` to a dedicated UI such as Globus while
keeping the same answer envelope for multiple-choice rounds. Start with the
generic Live Games tab so people on standalone and Ragtime plugin can answer
without a new UI for every game. Public cues are advisory; the host validates
the live round code and the actual application submission independently.

## Four-hex game codes (typed, backwards-compatible)

The first hex digit routes the player to a known game type locally, without
asking the receive-only host: `1xxx` = Trivia, `2xxx` = Minority Rules,
`3xxx` = vote for next game, and `4xxx` = vote for next band. The remaining
three hex digits identify the **specific** round. No game or band is predicted
in advance: only after a ballot is tallied does the host create a code for the
selected next game. A code does **not** contain the winning band or frequency;
players continue tuning according to the stream/net controller.

Player UX: **Live Games → enter 4-hex code → game-specific A–D prompt → submit.**
The game code also appears on the stream next to the deadline. No RF is
transmitted merely by entering a code; confirming an answer/vote is an
explicit action. The existing Data2G/Ragtime envelope is unchanged, including
the 64-bit session field carrying the 16-bit code. Older eight-hex codes
remain valid for submission and for existing persisted rounds; they cannot
reliably determine a game type without additional context.

The 4-hex namespace has **4096 non-reused identifiers per game type**. Codes
are checked against the persistent database even across restarts and events,
so historical/replayed packets cannot be mistaken for a future round. If a
type exhausts its reserved space, the host explicitly refuses to reuse a code
rather than silently accepting stale submissions. Continuous 24/7 hosting
will eventually require a versioned rollover/longer-code extension; plan this
before the namespace becomes crowded. The first hex digit has 15 available
nonzero type values, four assigned today.

## Globus Geography as an Arcade Live minigame

Geography is now a third party/host minigame and appears on the next-game
ballot. The first hex digit of its game code is **5**. Country-name and
callsign-prefix prompts alternate randomly according to the code's mode bit.
The four code-derived geographical markers A-D can be reconstructed *offline*
on both players' clients with the bundled atlas. **The target marker is chosen
separately and randomly by the receiving host**; the code itself does not
identify the correct choice. As with other Arcade Live games, the streamer or
net controller supplies the actual clue, receiver band, and deadline.

A standalone player enters `5xxx`, sees a local map with four lettered pins,
clicks a marker or its A-D button, and explicitly presses **Transmit answer**.
On supported Ragtime hosts, opening the 5xxx prompt also places four local
Globus markers; clicking one opens an A-D confirmation instead of sending RF.
On older Ragtime installations, the normal A-D choice works without Globus.
The host scores the correct letter as 100 points on reveal; game-vote and
band-vote intermissions remain unchanged. This version is **multiple-choice
map geography**, not arbitrary free-coordinate proximity scoring: it preserves
the existing single-byte on-air answer and one submission per station.

Run a synthetic geography stream board locally:

```sh
python3 -m radio_arcade.live_broadcast --demo --demo-game geography --windowed
```

The optional noVNC preview starts with Geography in its first round and cycles
into the existing party vote afterwards. No RF is transmitted in demo mode.

**Atlas compatibility:** the 5xxx locations depend on the bundled geography
atlas and a stable local shuffling algorithm. Updating country/prefix data or
point ordering may change the answer markers reconstructed from old codes.
Tests pin sample code-to-marker mappings; treat changes as a versioned protocol
migration rather than silently deploying incompatible host and client data.

## DX Challenge · Longest Check-In (6xxx)

The `6xxx` Arcade Live code identifies **DX Challenge: Longest Check-In**.
A player enters the code in **Live Games**, then explicitly opts in to share
a four-character Maidenhead grid (e.g. `CN85`). This is a coarse cell center,
not a GPS fix, FCC address or an inferred location. Both standalone Radio Arcade
and the Ragtime native plugin present an explicit **Transmit Check-In** action,
with optional local "remember my grid" control (default **off**). The app
never sends an automatic check-in or guesses the player's grid.

A grid has 32,400 possible four-character cells, so it fits in **two binary
payload bytes**. This uses the existing Radio Arcade App 1 `LIVE_SUBMISSION`
message and 4-hex game code; it costs **one additional payload byte over A–D**
without a separate location-registration message. Ragtime/Data2G framing
and retransmission/ACK behavior are unchanged; the host never replies over RF.
Clients must support the `6xxx` extension; old clients do not automatically
understand the two-byte grid payload.

The receive-only host accepts a check-in once per **callsign/round/grid**, and
an identically repeated check-in can add *distinct* SDR observations during
receiver rotation. Grid changes during the round are rejected. Actual receiver
identity, band and position must come from the **trusted receive-side
context**, e.g. the local Kiwi director's
`/run/radio/tuning-status.json` file with `kiwi_requested`, valid visit,
future `jump_at`, and valid `lat`/`lon`. The host does not accept SDR position,
receiver identity or distance from any RF packet. If no valid receiver
coordinates were supplied, the check-in still appears as heard, but **earns
no DX distance or points** until a subsequent confirmed receiver observation.

The leaderboard reports each callsign's **longest receiver-observed distance**
that round, computed with the great-circle distance from the *self-reported*
four-character grid center to the trusted receiver position. A station's
multiple SDR receptions are not summed. Once the round reveals, points are
`min(200, round(best_distance_km / 100))`, alongside the other game scores,
so an 8,400 km best reception is worth **84 points**. A new personal-best
observation generates an on-screen achievement; regional/global presets
provide a longer window to visit more SDRs. The Global Daily preset can keep
a DX round open for a full 24 hours. Receiver locations are independently
reported by the SDR director, but **a player's grid is unverified** and this
is a fun, voluntary on-air distance competition, not tamper-proof proof of
physical distance or transmitter location.

A dedicated, no-RF DX demo is available independently of the other preview:

```sh
RAGTIME_TEST_SOURCE=/storage5/dev/ragtime-arcade-test-20261204 \
  docker compose -f compose.ragtime-test.yaml --profile dx-preview up -d dx-preview
# http://10.168.1.109:6094/vnc.html
```

It uses synthetic call signs, grids and receivers, and never tunes/transmits.
The existing geography preview and two-station Ragtime test are left intact.

**Achievements:** the host awards informational New SDR / New band notices,
SDR #2 (and later) this round on distinct receiver observations, and a
**Personal DX record** on surpassing the callsign's observed record across
stored historical DX rounds. These events do not grant extra distance points:
only the single best reception in the current round determines score.

## Previous answer and active SDR map (broadcast overlay)

The broadcast's **Previous Answer** tile persists the last **revealed game**
result across new questions and game/band voting intermissions. It never shows
an answer to an open question, does not reveal vote winners as quiz answers,
and resets when a new event starts. The answer survives host restarts because
it is reconstructed from the persisted revealed-round database. Trivia shows
the correct option, Geography shows the winning country/pin, Minority Rules
shows the least-popular winning selections, and DX Challenge shows the farthest
scored receiver observation.

The footer displays the **country and Maidenhead locator of the current and
planned next SDR** whenever the trusted Kiwi director includes them; the
current SDR gets a small, dark, shadowed world inset that reuses the bundled
Geography coastline shapes **without map grid lines, labels or A-D markers**.
Only the current SDR's validated receiver-side latitude/longitude gets a
red glowing dot. Unknown locations remain explicitly unknown. The planned
next SDR shows country/grid as text rather than a false active-position dot.
All map rendering is read-only and generates no RF traffic.

## Optional 4-/8-hex game codes and read-only web companion

**Short game code:** `XXXX` (type nibble + 12-bit round identifier). It is
fully usable with just the on-stream question and A–D response, with no HTTP
connection and no new RF framing. **Optional extended code:** `XXXX-YYYY`,
accepted also as 8 uninterrupted hex digits. The extra 16-bit descriptor is
versioned (`01` in its high two bits), and describes a bundled question and
answer order, Geography clue, Minority Rules, game ballot, or supported band
ballot. The client reconstructs a full prompt and choices offline from that
code and its local data bank. Unsupported custom vote choices fall back to a
short code instead of presenting a wrong set of choices. **Both variants
transmit the exact same short ID and payload**: one A–D byte or the DX game's
two-byte opt-in grid. There are no extra data or registration packets.

The bank is **not a security boundary**: someone inspecting installed Trivia
questions can find correct answers, and an extended Geography code identifies
its chosen target. This feature is aimed at friendly participation, not a
proctored exam. There is no backwards compatibility requirement for the old
8-digit session syntax, which is now interpreted as an extended code.

**Optional public web side channel:** set
`RADIO_ARCADE_LIVE_FEED_ENABLED=1` on a *single host/stream process*. It binds
to `127.0.0.1:8767` by default, and exposes only three read-only endpoints:

- `GET /` — stylish, responsive, read-only public landing/spectator page
- `GET /api/live/v1/state` — `radio-arcade.live-cue.v1` snapshot with active
  prompt, choices, deadline, short + extended code, SDR context, public
  leaderboard, and previous answer
- `GET /healthz` — lightweight health check

Writes return HTTP 405, unknown paths return 404. No server-side TX, votes,
control operations, station-location guessing, hidden answers before reveal,
raw SQLite access, or unauthenticated administrative endpoints are present.
Actual RF submissions still require explicit player confirmation. The server
is disabled unless the environment variable is truthy.

```sh
RADIO_ARCADE_LIVE_FEED_ENABLED=1
RADIO_ARCADE_LIVE_FEED_BIND=0.0.0.0       # only for Docker/published port
RADIO_ARCADE_LIVE_FEED_PORT=8767
RADIO_ARCADE_LIVE_STREAM_URL=https://twitch.tv/YOUR_CHANNEL
RADIO_ARCADE_LIVE_STREAM_LABEL='Watch Live Stream'
```

Only serve the public port behind a trusted reverse proxy with TLS, optional
access controls, and rate limits when exposing it to the Internet. The JSON
is public by design; it contains public scores and callsigns but deliberately
omits volunteered DX grid details and receiver GPS. Optional CORS uses
`RADIO_ARCADE_LIVE_FEED_CORS_ORIGIN` (explicit origin, not `*`). Do not enable
this listener simultaneously in several engine processes sharing the same
port; the sample two-station Ragtime bench leaves it disabled. It defaults to
loopback rather than an unrestricted network interface.

**Client-side follow mode:** optionally set
`RADIO_ARCADE_LIVE_FEED_URL=http://HOST:8767` in a player environment. The
standalone Live Games UI and native Ragtime plugin read this feed in a small
background worker and display the current public show state and **Join current
show** action. That action opens the local choice/check-in confirmation;
no click on the website or HTTP update sends anything over the radio. If
unconfigured or offline, short and extended codes work completely locally.

**Isolated preview containers:** `compose.ragtime-test.yaml` publishes the
Geography broadcast at `:6093` and its read-only companion at `:6097`, and
the DX preview at `:6094` with companion at `:6096`. In the demo the Watch
Live link opens the corresponding noVNC broadcast preview, not a real Twitch
session. Operators can override this through `ARCADE_LIVE_STREAM_URL` and
`ARCADE_DX_STREAM_URL`. These previews use simulated receivers and check-ins;
no RF transmissions occur. The two-station test on `:6092` is independent.

The **stream** remains the shared audio/visual event (dramatic reveals, SDR
changes, player callouts). The **web companion** is an accessible, low-latency,
read-only guide and game-status page, useful when a viewer cannot watch video.
Neither is required for normal over-the-air play.

### Persistent public landing-site deployment

`compose.live-site.yaml` runs a **separate non-demo persistent website** with
its own `./.live-site-state/arcade-live.sqlite3` SQLite file; this directory is
excluded from git and survives container recreation. It does not silently
start games, invent answers/SDR receptions, transmit, or change the existing
stream and simulated test environments. It serves a bright STANDBY screen
between events, with an optional scheduled next show, the previous completed
event's winner leaderboard and most recently revealed answer, and a Twitch
watch button. The site remains up independently of active game sessions.

```sh
docker compose -f compose.live-site.yaml up -d site
# Persistent read-only site exposed at http://HOST:8767/
# Health endpoint: http://HOST:8767/healthz
```

The production container is explicitly configured as follows:

- Container HTTP bind: `RADIO_ARCADE_LIVE_FEED_BIND=0.0.0.0`
- Host port published on all interfaces: `0.0.0.0:8767:8767`
- `RADIO_ARCADE_LIVE_STREAM_URL=https://twitch.tv/tcarwash`
- Optional schedule: `ARCADE_LIVE_NEXT_SHOW_AT=2026-12-12T18:30:00-08:00` and
  `ARCADE_LIVE_NEXT_SHOW_TITLE="Regional Relay"` (omit until known)

The site reads the **shared host SQLite event DB**. To show real hosted
sessions, the Arcade Live host must use **the same persisted DB file** (set
`RADIO_ARCADE_LIVE_DB=/storage5/dev/radio-arcade-production-20261204/.live-site-state/arcade-live.sqlite3`
for the actual Radio Arcade host process on this machine, or mount the same
DB into another container). This
is not automatically the database of a separate standalone client or Ragtime
process; do not mistake an idle site for a broken receiver if the game host
uses a different database. Syncing the game host and site to one DB is required
before expecting live public event data in production. For an alternate existing
host database, point `RADIO_ARCADE_LIVE_DB` and mount its directory accordingly.

For `https://arcade-live.ag7su.com`, terminate TLS at the user's existing
reverse proxy and route `/` and `/api/live/v1/state` to the published host
port `8767`. DNS alone does not create the proxy route. Keep the demo sites
on `:6093/:6094` and their HTTP companions on `:6097/:6096` separate.

### NetBird PIN for spectators + header authentication for player clients

NetBird's HTTP reverse proxy has **two different authentication flows** that
may be enabled *together* for one public service:

- **PIN Code:** the spectator enters the operator-configured PIN into the
  NetBird browser authentication page. This is a regular form login, **not**
  an API request header. It grants access to the public read-only companion
  site only if that site is the configured proxy upstream.
- **Header Auth:** the native Arcade Live client sends a static custom header
  (`X-Arcade-Feed-Key: ...`) or `Authorization: Bearer ...` on each HTTP
  read of the public show state. NetBird verifies it at the proxy and strips
  the credential before forwarding to our backend. The client never sends
  PIN-login form submissions and never uses the header for RF transmission.

Configure this on **NetBird → Networking → Reverse Proxy → Services →
arcade-live.ag7su.com → Authentication**. Add PIN Code and Header Auth
with separate credentials, then confirm the service forwards to
`http://HOST:8767` and its HTTPS certificate is valid. In the player client:

```sh
RADIO_ARCADE_LIVE_FEED_URL=https://arcade-live.ag7su.com
RADIO_ARCADE_LIVE_FEED_AUTH_HEADER=X-Arcade-Feed-Key
RADIO_ARCADE_LIVE_FEED_AUTH_VALUE='a-long-random-secret-configured-in-NetBird'
# Or use AUTH_HEADER=Authorization with AUTH_VALUE='Bearer <secret>'
```

The HTTP follower attaches the configured header only to its selected feed
origin, refuses insecure non-loopback HTTP with credentials, disables all
redirect following to prevent cross-origin header leaks, rejects unsafe
header names and control characters, and **never displays/logs the secret**.
When configured auth is invalid, the UI still supports manual offline codes;
it simply does not connect to the feed. Credentials must be configured by the
operator; the test/demo clients leave them empty.

To show the browser PIN on the Arcade Live stream, configure the **broadcast**
process (not the HTTP server) with the same numeric PIN you entered in NetBird:

```sh
RADIO_ARCADE_LIVE_NETBIRD_PIN=123456 # replace with actual NetBird PIN
```

The upper-right overlay displays **WEB PIN 123456** while the broadcast runs.
The PIN must be 4–12 ASCII digits; it is never generated from a private header
credential and is never published through the public feed API. The isolated
6093/6094 simulation previews show **DEMO PIN 246810** by default, which is
illustrative only and *does not authenticate with NetBird*. To disable the
badge in the previews, explicitly set `ARCADE_LIVE_NETBIRD_PIN` to an empty
value and recreate the preview containers. The real stream must be launched
using the `radio_arcade.live_broadcast` renderer for this overlay to appear;
an unrelated Twitch streaming container does not automatically inherit it.

**Security tradeoff:** putting the PIN on public Twitch makes it accessible to
every viewer. Only enable it for the intentionally public **read-only** Arcade
Live companion; don't reuse that PIN for an admin interface, private service,
or a permanent authentication secret. PIN rotation must be performed in
NetBird and the broadcast environment together. The website itself remains
read-only regardless of which NetBird auth method the viewer uses.

### Built-in AG7SU default and untracked NetBird credentials

The distributed clients include a **public default show host** named
**AG7SU Arcade Live** at `https://arcade-live.ag7su.com`. No header secret
or other private data is included in the source tree, packaging, or Git
history. First launch follows AG7SU by default, except when an explicit
`RADIO_ARCADE_LIVE_FEED_URL` is provided (which continues to take priority,
e.g. in the simulated 6092 client bench). Users can select Manual / offline
or any saved third-party host at any time.

The built-in host reads an optional authentication header at runtime from:

```sh
RADIO_ARCADE_AG7SU_AUTH_HEADER=X-Arcade-Feed-Key
RADIO_ARCADE_AG7SU_AUTH_VALUE='the-real-credential-in-an-untracked-env-file'
```

When `RADIO_ARCADE_LIVE_FEED_URL` is absent or matches the public AG7SU
hostname, it can also use `RADIO_ARCADE_LIVE_FEED_AUTH_HEADER` and
`RADIO_ARCADE_LIVE_FEED_AUTH_VALUE` already configured in the local process
environment. The bundled host **stores no secret whatsoever**; the GUI only
shows whether a credential is configured. The current credentials remain in
`/storage5/dev/ragtime_stream/.env`, which is outside the Radio Arcade repo.
For the isolated two-client bench, deploy with
`docker compose --env-file /storage5/dev/ragtime_stream/.env -f compose.ragtime-test.yaml up -d ragtime`
so Docker passes only the selected authentication variables into the client.
Do not commit the `.env` file, generate example files with actual tokens, or
print the result of `docker compose config` while secrets are supplied.

Hashing the value would not authenticate to NetBird unless NetBird were
reconfigured to expect that hash as the bearer value; in that case the hash
itself becomes the secret. Keeping an environment reference, **not a
plaintext or hashed credential in Git**, is the correct approach. The repo
`.gitignore` excludes `.env` and `.env.*` while permitting safe examples.

### Saved client show-host profiles (standalone + Ragtime)

Clients no longer require manual environment setup each question. In the
standalone Radio Arcade client, open **Live Games → Show sources…**; in
Ragtime's native **Arcade Live** tab, choose **Show sources**. AG7SU Arcade Live is offered as the public default; users can also configure
friends' and clubs' independent hosts.
Both clients let users:

- **Add, rename, edit and delete** show hosts, with an optional *per-host*
  NetBird `X-Arcade-Feed-Key` / `Authorization` value.
- **Select a saved host** without reentering its URL or secret on each round;
  the last-selected host is restored on the next client launch.
- **Manual / offline:** stop following any web feed and continue entering
  the standard 4-character or extended 8-character code announced by *any*
  host, even if another source is selected, offline, unavailable or rejected
  for authentication.
- **Default configured feed:** optional selection backed by the previous
  `RADIO_ARCADE_LIVE_FEED_URL` environment setting, preserving compatibility
  for deployed testing and automation.

The active feed affects **only** the read-only question/score display and the
**Join current show** shortcut; selecting, editing or deleting a host never
causes a radio transmission or retunes a receiver. All RF submissions require
an explicit existing answer/check-in confirmation and continue using the same
short round ID. One feed is followed at a time; saved sources can be switched
at any time. Users do not need to be connected to a feed to play another
operator's on-air game.

Profiles are stored locally by callsign beside the engine's normal SQLite
store, in `live-feed-hosts-<CALLSIGN>.json`, with owner-only (`0600`)
permissions, atomic writes, and no credential in client logs or displayed
settings. This is **local file protection, not encrypted credential storage**:
protect your device and backups. The desktop Qt editor masks header secret
input and never redisplays a saved value. Ragtime's native plugin ask API
currently lacks a password-style field, so entering a *new* header secret in
its setup form **is visibly typed**; the saved value is never repopulated.
Use a private screen for setup, and do not paste credentials into stream chat
or a shared/public display. Authenticated requests require HTTPS (except
localhost), and HTTP redirects are never followed with credentials.

The **Watch Live** button in both player clients opens the selected host's
public stream URL in the system browser, including during standby. Hosts
advertise it in the read-only state response using the existing
`RADIO_ARCADE_LIVE_STREAM_URL` setting. AG7SU has a built-in Twitch fallback
for older or unavailable feeds. No RF or authentication header is sent by
the browser-launch action. Other hosts without a stream URL leave the button
disabled.

### Streamer desktop styling and persistent window positions

The standalone **Live Games** Qt control window uses the full dark Arcade
color palette (including the document browser and buttons). Its public
NetBird **WEB VIEWER PIN** banner is visible when the stream container
sets `RADIO_ARCADE_LIVE_NETBIRD_PIN`; the native Ragtime Live tab sidebar
shows the PIN as well. The 16:9 `BroadcastCanvas` keeps its own dark-glass
PIN pill. Never display a private NetBird Header Auth credential here.

The production Ragtime desktop can mount
`scripts/stream-window-layout.py` at `/opt/window-layout.py` and start it
in `launch-stream.sh` with `python3 /opt/window-layout.py &`. The watcher
uses `wmctrl` to remember Ragtime, Data2G, Radio Arcade, Live Games, and
the broadcast's `(x,y,width,height)` in
`/state/arcade/window-layout.json`, which is on an existing persistent
Docker volume. It restores each window once when that window appears, and
then saves later user moves/resizes. The old unconditional startup
`wmctrl` reset block must be removed to avoid overwriting saved layouts.
Only coordinates and generic window identifiers are stored, not titles
or user secrets. The layout watcher runs independently of game state or
RF; no radio/stream protocols change.

The 6092 two-client simulated test was refreshed for visual UI testing;
changing the streaming container is independent of merging the integration
branch into main.

### Embedded player interface and long-running scores

The standalone **Radio Arcade → Live Games** window and native Ragtime
**Arcade Live** tab both contain a permanent game controller. Players may
enter a 4-hex code (uses stream/net-controller context) or an extended 8-hex
code (reconstructs offline challenge content and answer choices). No
per-question modal popup is needed. The standalone window includes an inline
Globus Geography map and larger answer buttons, plus a four-character grid
field for voluntary DX check-ins. Ragtime's native tab includes its own
4-/8-character code entry in the toolbar, canvas/side-panel answer controls,
and the existing Globus location layer when supported. Selection is **local**:
only the explicitly labeled Transmit button requests an RF packet. An
optional read-only feed makes **Join current show** a one-click load and
keeps the joined player's challenge current across subsequent rounds, resetting
the answer choice each time; it does not automatically transmit. Players
can manually type codes for games hosted elsewhere, independently of the
selected web feed. The on-air payload/framing and RF budget are unchanged.

The 16:9 **Broadcast View** has a measured-width, full-text Web Viewer PIN
panel in its upper-right header, no longer the clipped 211-pixel pill. The
background and all answer controls stay in the existing dark Arcade style.

**Scoring:** `LiveGames._scores(event_id)` sums earned points over **all
revealed scoring rounds in the event** (not just the most recent question).
Trivia, Minority Rules and Geography award 100 points per correct/winning
answer; DX Challenge awards its recorded distance-based points. Voting rounds
award nothing. `_scores()` without an event ID computes the **all-time** totals
over the retained host SQLite database; starting another event resets the
current-event leaderboard but not the all-time leaderboard. These are host
scores and are **not automatically merged across unrelated operators' hosts**.

### Official US amateur-radio licensing exam Trivia bank

Arcade Live Trivia uses a pinned **NCVEC public-domain question pool** (not
hand-written electronics quiz questions). The bundled bank contains:

- 397 non-figure Technician questions from the 2026–2030 pool (in effect July
  2026–June 2030)
- 418 non-figure General questions from the 2023–2027 pool
- 571 non-figure Amateur Extra questions from the 2024–2028 pool

Total **1,386 questions**, with official `T/G/E` question IDs, the original
question/answers, correct choice, and fixed per-pool provenance hashes in
`radio_arcade/data/ncvec-2026-v1.json`. Figure-dependent questions are
excluded because every standalone and Ragtime client must be able to play
without seeing a schematic. During events, question selection avoids repeats
until the available bank is exhausted. The bank is bundled in both standalone
and Ragtime plugin packages, so an offline eight-character extended code can
reconstruct the entire question and A–D options without HTTP or extra RF.
A 14-bit descriptor now encodes an 11-bit bank index plus a 3-bit selection
of eight balanced answer permutations. The 4-hex RF session code and the
1-byte A–D reply are unchanged. This is an intentionally frozen protocol bank:
updating, removing or reordering questions requires a *new bank version*;
otherwise previously announced codes could silently resolve differently in
clients using a different release. As with every publicly available test pool,
answers can be inspected; the game is for fun and practice, not secure exams.

NCVEC public sources and validity:
- https://ncvec.org/index.php/2026-2030-technician-question-pool
- https://ncvec.org/index.php/2023-2027-general-question-pool-release
- https://ncvec.org/index.php/2024-2028-extra-class-question-pool-release

The machine-readable data was obtained from
`https://github.com/russolsen/ham_radio_question_pool` at commit
`6122699c9541f26d88298db379b5e252885c42a2`; the exact input file SHA-256
hashes are embedded in the generated manifest. To reproduce the frozen bank:

```bash
git clone https://github.com/russolsen/ham_radio_question_pool.git /tmp/ncvec-pools
git -C /tmp/ncvec-pools checkout 6122699c9541f26d88298db379b5e252885c42a2
python3 scripts/build_ncvec_trivia_bank.py /tmp/ncvec-pools
python3 scripts/sync_ragtime_plugin.py
```

Do not regenerate from future upstream revisions without intentionally
changing the bank/protocol version and verifying client interoperability.
