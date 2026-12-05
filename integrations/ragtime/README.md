# Radio Arcade for Ragtime

Ragtime plugin API v1, **App number 1**. Ragtime alone owns Data2G, the
radio, PTT, CW identification, gear, budgets and whether the plugin may send.

On current Ragtime `main`, Radio Arcade opens as a **native plugin experience**
inside Ragtime. The lobby has a dashboard, game library, filterable tables,
invitation and history views, and quick-start game cards. Each session has its
own tab with a consistent overview, move history, table chat, how-to-play guide,
and contextual actions. Tic-tac-toe, Connect Four, Nim, Hexxagon and Signal
Siege have playable native boards and controls. More specialized games use
**Open full game** to launch the existing Qt desktop window or localhost
browser interface. The lobby also retains **Open full app** for the complete
standalone experience. Old Ragtime builds without plugin tabs fall back to
that same desktop/browser frontend. All views share the existing v6 game engine; the
plugin never opens Data2G itself for transmission. An explicitly enabled, receive-only stream compatibility listener can optionally open the legacy RAGAMES group to count old native Arcade Live packets. The native canvas deliberately retains
Radio Arcade's midnight-blue arena, mint/violet/amber visual identity, branded
game cards and turn banners, while Ragtime renders its own tabs, menus, lists
and input controls. Game boards stay readable in both Ragtime themes.

**Ragtime PR #229 (notice links):** On Ragtime builds supporting
`notice.opened`, clicking **Radio Arcade** after a game-invitation notice
in the Broadcast or Session tab opens the corresponding saved game tab.
This works for both our own sent invitations and ones received from another
station. If the notice describes a game we don't have locally (or its App
record can't identify a game safely), the click opens the lobby instead.
The action only navigates the UI: it doesn't accept an invitation, create
a session, or transmit.

**Ragtime PR #231 (chat cards):** On Ragtime builds that answer cards=true,
Radio Arcade puts invitations and game state into native chat cards. An
invitation offers **Accept** and **Open game**. The game card updates in place
as the table starts and moves, with a clear **Your turn** / opponent-turn
status and an **Open game** action. Clicking the picture or Open game only
opens the local game tab. Clicking Accept is an explicit operator action that
sends the normal Radio Arcade ACCEPT App packet; it does not send a chat line.
Cards are station-local and consume no airtime. The current game protocol has
no decline-invitation action, so the card does not offer a misleading Decline
button. Older Ragtime builds that don't advertise cards retain the plain
chat.note fallback. Ragtime's Python SDK **1.8.0** is bundled with source
installs and ZIP releases, so no separate SDK installation is needed.

## Unified ZIP (preview: no Python or PySide6 to install)

A new **Unified Radio Arcade plugin packages** GitHub Actions workflow builds
one platform-specific ZIP for macOS, Windows and Linux. The ZIP embeds a
self-contained Ragtime plugin runtime and an independent full-game viewer,
so installing it through **Settings → Plugins → Install plugin…** needs no
Python installation, pip, Qt installation or separate downloaded desktop app.
Click **Open full app** to open the existing local game interface in a
companion window. The plugin's native tabs still work without that window.

The Mac window is a small native Cocoa/WebKit app; Windows and Linux use
an Edge/Chrome/Chromium application window when available and otherwise the
default browser. The viewer does not own the modem or start another radio
session. These bundles are **unreleased previews** until native platform
installation tests are complete; macOS builds need signing/notarization for
normal Gatekeeper distribution. The source ZIP procedure below stays fully
supported. Details: `docs/UNIFIED-INSTALL.md` in the repository.

## Install from a source checkout (Ragtime's intended workflow)

1. Clone [Radio Arcade](https://github.com/tcarwash/radio_arcade) or download
   the repository's source archive and extract it.
2. Open Ragtime **Settings > Plugins > Install plugin...**.
3. Select **`integrations/ragtime/plugin.json`** within the checkout, then
   enable **Radio Arcade** in the Plugins dialog.

That's it. Ragtime copies the entire folder containing `plugin.json`. This
source folder already contains `main.py`, `radio_arcade/` (all games and
assets), `ragtime_plugin/` (Jeff's MIT-licensed Python SDK), and both MIT
licenses. No separate Ragtime checkout, `pip install`, plugin build script,
or SDK setup is needed. The radio and modem remain owned by Ragtime.

## Install from a downloadable ZIP (no source checkout)

Download an archive from the
[Radio Arcade Ragtime plugin release](https://github.com/tcarwash/radio_arcade/releases/tag/v0.3.0-rc.3):

- **Linux/macOS:** `radio-arcade-ragtime-0.3.0-rc.3-linux-macos.zip` (`python3`)
- **Windows:** `radio-arcade-ragtime-0.3.0-rc.1-windows.zip` (`py -3`)

Use the **same** Ragtime **Settings > Plugins > Install plugin...** dialog to
select the release ZIP and enable it. The ZIP is built from the exact source
plugin directory described above. Python 3.9+ is supported for the native plugin and browser-only mode. Native Ragtime
tabs need no GUI packages; optional **Full UI** launches a PySide6 desktop
window if available, otherwise a localhost browser interface. Reinstalling
from a newer checkout/ZIP replaces plugin code but retains Ragtime's separate
per-plugin data directory.

### Optional native full-game window (PySide6 on macOS)

Installing the **Ragtime plugin** copies files, but does not run `pip` or
install third-party Python packages into Ragtime's Python environment.
This is intentional: Ragtime-native tabs and the local browser fallback need
no PySide6. Only **Open full app** / the standalone Qt desktop needs it.

For an optional Qt window on a Mac, use the **same interpreter Ragtime runs
for this plugin**, which is configured as `python3 main.py` in the macOS ZIP:

```sh
# Check which python3 your current shell resolves, and whether it has Qt:
python3 -c 'import sys; print(sys.executable); print(sys.version)'
python3 -c 'from PySide6.QtWidgets import QApplication; print("Qt installed")'
# If it's the right interpreter but Qt is missing:
python3 -m pip install 'PySide6>=6.6'
```

Python installations may be managed by Homebrew, pyenv or virtualenv; some
reject system-wide pip installs. Use a dedicated environment when appropriate
and configure the plugin's `run` command to use that environment's Python.
**Installing PySide6 into an unrelated Python does not help.** The updated
plugin writes its actual interpreter and version to the plugin stderr/log
when imports fail. On Python 3.14, the `str | None` annotation is normally
valid; a persistent crash needs the complete plugin traceback, not a guess
based on the terminal Python version.

Alternatively, for the **standalone project source checkout** (not the Ragtime
plugin), `python3 -m pip install -e '.[desktop]'` installs the desktop Qt
extra as declared in `pyproject.toml`.

If the Plugins log says `No module named 'ragtime_plugin'` or
`No module named 'radio_arcade'`, you likely installed an older/incomplete
checkout. Select `integrations/ragtime/plugin.json` from an up-to-date
source checkout or the latest release ZIP again. The installed folder must
contain both Python packages beside `plugin.json`.

## Development and optional command-line installation

The source plugin's `radio_arcade/` directory is a generated, checked-in mirror
of the main `radio_arcade/` package, to satisfy Ragtime's folder-copy installer
without requiring changes to Ragtime. Before committing engine changes, run:

```sh
python3 scripts/sync_ragtime_plugin.py
python3 scripts/sync_ragtime_plugin.py --check
```

The second command and ZIP builder fail if the source plugin is stale.
Ragtime's Python SDK is vendored with its MIT license; update it explicitly
with `python3 scripts/sync_ragtime_plugin.py --sdk ../ragtime` if needed.
Build the two release ZIPs with no Ragtime checkout required:

```sh
python3 scripts/build_ragtime_plugin.py
python3 scripts/build_ragtime_plugin.py --platform windows
```

For scripted installs, instead of using the UI:

```sh
python3 integrations/ragtime/install.py
```

The optional `--config /path/to/ragtime.ini` or `--to /path/to/plugins`
sets a custom target. The old `--ragtime` flag is accepted but no longer
needed. To test without installation use `ragtime --plugin
/path/to/radio_arcade/integrations/ragtime`. Game history is kept in
`RAGTIME_DATA_DIR`, separate from standalone Radio Arcade.

## Two-station mock (native tabs or four windows, no RF)

From the Radio Arcade checkout on a Linux desktop:

```sh
python3 scripts/ragtime_two_station.py start
python3 scripts/ragtime_two_station.py status
python3 scripts/ragtime_two_station.py stop
```

For the **native tabs** layout (two Ragtime windows, embedded Radio Arcade):

```sh
python3 scripts/ragtime_two_station.py start --native-tabs
```

If you compiled a separate Ragtime checkout/build with the port-offset patch,
add `--build-dir /path/to/ragtime/build-arcade-native` to `start`.

The launcher uses a private set of settings and App 1 plugin files under
`~/.local/state/radio-arcade/ragtime-two-station`. It launches a fake-air
backend, two **Ragtime** desktop instances and two **Radio Arcade Qt** game
windows automatically. The default stations are `AG7SU` and `K7ABC` on the
same simulated air. Each has separate history and game state. It never
connects to a real Data2G host or radio and does not change your normal
Ragtime configuration.

The Ragtime fake-air backend needs the `--port-offset` option (in Ragtime's
`feat/fake-air-port-offset` branch, rebased onto upstream `main`). The default offset 400 uses localhost
KISS/commands `8500/8700` and `8510/8710` so it can run beside a normal
fake-air bench on the original ports. Another offset may be selected with
`--port-offset N`; occupied ports cause a safe startup failure.

To test reproducibly without opening desktop windows:

```sh
python3 scripts/ragtime_two_station.py start --headless --smoke-seconds 8
```

The demo uses Ragtime's `w48-qpsk-r1/2` broadcast mode by default on
this *mock* only, so a full game can fit inside Ragtime's ordinary 60-second
plugin airtime budget; slow modes can queue later moves until that budget
replenishes. An existing mock configuration with a blank mode is upgraded at
launch. Operator-selected nonblank modes are preserved.

After starting the bench, run a **real end-to-end fake-air gameplay check**:

```sh
python3 scripts/ragtime_two_station_e2e.py
```

It creates a fresh tic-tac-toe game, invites/accepts across the two Ragtime
processes, sends one move, and checks that both Radio Arcade boards agree. It
uses the local mock HTTP APIs and fake air only, without opening a rig or
Data2G hardware host. Do not run it during a manual game you want undisturbed.

For optional protocol diagnostics, start with `--debug`, which writes
`bridge-transport.log` inside each station's plugin data folder.

For an impaired link, add `--loss 15`. For extra fake stations, use
`--bots 2`. Each instance logs to `logs/` below the private state folder.
`stop` terminates only processes this launcher started and retains the
settings/database history for another run. Closing the game window doesn't
terminate its owning Ragtime process; use `stop` when finished.

To play: use **Radio Arcade → New game...** in the native Ragtime tab (or
station A's Ragtime callsign menu) to invite station B. Station B can accept
from its Arcade lobby, game tab, full window or Ragtime's station menu. Native
Tic-tac-toe, Connect Four, Nim, Hexxagon and Signal Siege boards expose only
their game-specific actions, and only when the local station can play. The
per-table side panel shows players, turn state, last move, move history, chat
and instructions; incoming chat gets an unread count until the Chat panel is
opened. Ragtime chat notes announce invitations, received messages and turns
that pass to your station. A closed game tab also triggers Ragtime's local
system beep on your turn; no beep is needed while that game's turn banner is
already visible. This is a local attention cue, not an RF transmission.
Clicking an invitation's Radio Arcade notice opens
the corresponding game tab. Ragtime owns PTT, airtime scheduling, and
connection/session state; the game window uses the same Radio Arcade engine,
not a second KISS socket.

## No-RF verification

From the Radio Arcade checkout, with Ragtime's SDK on the import path:

```sh
PYTHONPATH=../ragtime/plugins/python:. python3 -m unittest discover -s tests \
  -p 'test_ragtime*.py' -v
```

The tests pair two `FakeRagtime` stations to exchange invitations, moves,
ACKs, and chat without a rig, audio device, or Data2G host. A smoke test of
an installed plugin may also exercise its JSON-RPC hello and shutdown over
pipes. A real-radio field test remains separate and opt-in.

## Find Players and table organization

Choose **Find Players** from the lobby's branded action or **Actions** menu.
Select **Any game** or a specific game, then press **Call CQ**. With Hands
enabled for Radio Arcade in Ragtime (Settings → Plugins), the CQ opens one
host-managed response window. The recent-player table lists heard CQs and
compatible Hand replies, with the responding callsign, game and received S/N
when available. Select a station and confirm a normal directed game
invitation. Expired entries cannot be invited through this view.

**Available to play · answer CQs** is an explicit, session-only opt-in to
automatically raise one Hand for a compatible game while looking for players.
Use **Answer CQs for…** to select the games you want to respond to.
These game preferences are saved locally, independently of the outgoing
CQ game selection. If the host cannot yet open a Hand window, the CQ
remains pending until Ragtime can accept it.
Opening the tab, selecting a game, or enabling availability sends nothing.
If Hands are unsupported or disabled, classic CQ remains available; a single
CQ never deliberately sends both formats. Games outside IDs 1–16 use
classic CQ. See `docs/ragtime-plugin-hand-support.md` for the wire format
and validation details.

Use **Set aside (keep game and moves)** in an open game's **More** menu, or select the
same action from the lobby's **Table actions**. This does **not** delete the
session, erase moves, resign, or notify anyone; it only hides the table on
this station. The engine continues to receive and save game updates. Set-aside
items are excluded from the normal counters and lists and can be restored
from **Actions → Tables set aside** or the **Tables set aside** filter. Completed
or cancelled games can still be archived separately. Past chat cards remain
in Ragtime's chat history; hiding suppresses future local game-card updates.

## Game status shortcuts and recovery

Canvas typography uses a consistent hierarchy for game names, opponent
callsigns, match IDs, turn status, and button labels. Long labels are elided
against the *available pixel width* rather than arbitrarily truncated by
character count; this keeps narrow Ragtime windows readable and prevents the
revision badge from running beyond the status banner.

The five Radio Arcade lobby counters are interactive, not just statistics:
**In Play**, **My Turn**, **Waiting**, **Invitations**, and **History** switch
both the Ragtime game table filter and the full-width canvas to matching
games. Each card shows its opponent station, match ID, and current status,
and opens the corresponding table without transmitting a packet. The native
filter dropdown remains available for keyboard and screen-reader use.
**My Turn** excludes any move awaiting confirmation; that game is listed
under **Waiting** until the commit arrives. Waiting also includes games
waiting for other players or outstanding invitations you sent. Incoming
invitations have their own counter and can be accepted from the game tab.

On an active game, **Resync** requests an authoritative snapshot via Radio
Arcade's existing protocol. **Instant Replay** uses stored confirmed public
board snapshots and local playback controls (previous, play/pause, next, live),
without radio traffic. While a guest's valid move is awaiting commit, supported
native game boards show the proposed change transparently; the confirmed
position and turn are unchanged until the coordinator commits it. Replay
never advances or transmits a move, and the full client remains available for
specialized titles.

## Branded native-tab actions

The Radio Arcade canvas paints its own mint primary and violet secondary
actions for **New game**, incoming invitations, **Start game**, additional
players, and the deliberate **Open full game** handoff. An invitation or
playable turn gets a prominent action above the game library. Canvas actions
activate on mouse release inside the button; hover, focus, and disabled/game
state are handled by the plugin, with a fresh session validation on activation.
For keyboard-only use, the same commands remain in Ragtime's native **Actions**,
**Table actions**, and **More** menus. Ragtime itself is not modified.

## Capabilities

- Native Ragtime home: activity counters, quick-start game cards, game
  library, and filters for all tables, invitations, active games, your turn,
  and match history.
- Per-game native tabs: player/turn status, contextual accept/start/invite,
  sync and pending-action resend, move history, table chat with unread count,
  game guides, and archive/restore/forfeit actions.
- Native boards and game-specific controls for Tic-tac-toe, Connect Four, Nim,
  Hexxagon and Signal Siege. Their Ragtime tabs do not imply that the full app
  is required. Specialized games keep their existing full desktop/browser
  interfaces, with an explicit **Open full game** action, rather than being
  forced into a generic board.
- Ragtime notice links open the matching saved game; Ragtime chat notes cover
  invitations, game CQ, received table chat, and transitions into your turn.
  When the relevant game tab is closed, a turn transition also uses Ragtime's
  local system beep; an already-visible turn banner avoids redundant beeps.
- Ragtime callsign menu: open the lobby, invite to any installed multiplayer
  game, and ask the operator to start a Ragtime ragchew.
- Shared Radio Arcade engine: turns, sessions, two-player and hosted tables,
  chat, persistence, application ACK/retry, and game recovery.
- Broadcast App records and the partner's Ragtime session path where supported.
- Partial-frame reassembly for Arcade frames larger than Ragtime's App-record
  room; original bytes are used without wrapping when they fit.
- Ragtime send-state queue coalescing: repeated application retries while an App
  message is still queued don't generate duplicate Ragtime queue entries.
- Receiving respects the authenticated App sender: records whose embedded
  callsign does not match are discarded.
- Ragtime notes for invitations and game CQ, and operator-activity reporting on
  deliberate UI actions.

## Limits and safety

- The plugin does not control Ragtime's modem, TX, CW ID, or session lifecycle.
  Radio settings in the embedded Arcade window are unavailable; use Ragtime.
- Ragtime owns Hand timing, channels, callsign encoding and operator
  permissions. The plugin sends only a 32-bit versioned application value.
  Hand replies are off by default and require compatible game interests;
  a hash-only responder cannot be invited until its callsign is resolved
  by the host. Basic App-record invitations and legacy CQ still work.
- Ragtime may hold or reject traffic for budget, operator-presence, host, or
  safety conditions. A send marked *transmitted* is not necessarily received.
  Radio Arcade retains its own application-level ACK/commit and sync logic.
- A lost fragment on D2G requires Radio Arcade's normal retry/recovery; Ragtime
  sealed App sends are not enabled by default to avoid unbounded repair airtime.
- Browser UI listens only on 127.0.0.1 and checks Origin/Host headers for POSTs;
  its local JSON API has no authentication, so do not tunnel or publish its port.
- Radio Arcade packets are readable over the air. No secrets or hidden hands.
- Installation and RF use are opt-in. No radio keying occurs in local unit tests.


### Cold-start CQ without REF (0.3.1)

Hands are responses to a broadcast CQ. Ragtime requires a `REF` from a
decoded burst before it confirms Hands capability. When an operator's CQ
is rejected with `hands_unavailable`, Radio Arcade makes **one plain
broadcast CQ** instead. Peers can reply via directed game invitation.
Once Hands is detected, the next requested CQ uses the three-byte compact
CQ and the normal Hands response window. Nothing is transmitted just from
opening Ragtime or the Arcade tab.

There is **no Cancel CQ control or new timeout/expiry feature**. Ragtime's
plugin SDK cannot withdraw an accepted outgoing packet, so such controls
would be misleading. Queued broadcasts report Ragtime's actual state.
See `docs/ragtime-plugin-hand-support.md`.

## Legacy Arcade Live receive compatibility (stream only)

Standalone Radio Arcade now defaults to **Ragtime-compatible (D2G)** framing on fresh settings. Existing explicitly saved `native`/RAGAMES preferences remain unchanged. Choose the framing option in the standalone settings to switch.

On a stream with a local Data2G host, set `RADIO_ARCADE_LEGACY_RX_ENABLED=1` in the Ragtime plugin process environment. It starts a separate **receive-only** KISS client and opens `BCAST OPEN RAGAMES` locally. It forwards *only* decoded native `LIVE_SUBMISSION` records to the existing live game engine. It cannot transmit, acknowledge, join tables or change a radio mode. Set optional `RADIO_ARCADE_LEGACY_RX_HOST`, `RADIO_ARCADE_LEGACY_RX_COMMAND_PORT` and `RADIO_ARCADE_LEGACY_RX_KISS_PORT` if needed (defaults `127.0.0.1:8300` and KISS `8100`). This helper requires local access to the Data2G command and KISS ports; do not expose them publicly. It reconnects on failure, and remains disabled on normal Ragtime client installations.

Set `RADIO_ARCADE_RX_TRACE_FILE=/state/arcade/live-ingress.log` to log `packet_decoded`, accepted, duplicate and rejected Live game submissions by **group, callsign, round code and reason**. Ragtime-framed packets also log `ragtime_app_record`; legacy listener connection health logs `legacy_group_opened` or `legacy_group_unavailable`. Missing receiver coordinates are identified as valid but unscored DX check-ins. This log contains no raw RF payload, user-entered answers, secrets or credentials. A callsign in the Data2G monitor alone is not a confirmed application check-in.
