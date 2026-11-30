# Radio Arcade for Ragtime

Ragtime plugin API v1, **App number 1**. Ragtime alone owns Data2G, the
radio, PTT, CW identification, gear, budgets and whether the plugin may send.

On current Ragtime `main`, Radio Arcade opens as a **native plugin tab** inside
Ragtime: the Games lobby lists active tables and invitations, and each table
can open in its own tab with status, chat, and action controls. Tic-tac-toe and
Connect Four have playable canvases (mouse-to-move) within Ragtime. Games with
specialized interfaces use **Full UI** to open the existing Qt desktop window
or localhost browser interface. Old Ragtime builds without plugin tabs fall
back to that same desktop/browser frontend. All views share the existing v6
game engine; the plugin never opens Data2G itself.

## Install from a downloadable ZIP

Download a ready-to-install archive from the
[Radio Arcade Ragtime plugin release](https://github.com/tcarwash/radio_arcade/releases/tag/ragtime-plugin-v0.2.1):

- **Linux/macOS:** `radio-arcade-ragtime-0.2.1.zip` (Python command `python3`)
- **Windows:** `radio-arcade-ragtime-0.2.1-windows.zip` (Python Launcher command `py -3`)

Install Python **3.10 or newer** and ensure the appropriate launcher is
available in the environment from which Ragtime starts. In Ragtime, open
**Settings > Plugins > Install plugin...**, choose the downloaded ZIP and
enable **Radio Arcade**. The ZIP includes the game engine and assets,
Ragtime's compatible Python SDK, and both projects' MIT licenses; there is
no requirement to clone either repository or install a second modem host.
**Do not select `integrations/ragtime/plugin.json` from the GitHub source
checkout or the GitHub-generated source archive**: that development folder
alone lacks the bundled SDK and engine. Install the **release plugin ZIP**
using Ragtime's ZIP chooser; it must contain `ragtime_plugin/` and
`radio_arcade/` next to `main.py` and `plugin.json`. If Ragtime logs
`No module named 'ragtime_plugin'` or `No module named 'radio_arcade'`,
reinstall from the release ZIP (which replaces the incomplete plugin).
Native Ragtime tabs need no GUI Python packages. The optional **Full UI**
button opens a PySide6 window when available, or a localhost browser UI.

When Ragtime reports a missing Python launcher, install Python 3.10+ and
restart Ragtime so it can find the command. To update, install the newer ZIP
over the existing plugin; saved tables remain in Ragtime's separate plugin
data directory.

## Install from a working tree (development)

The installer copies the Ragtime Python SDK and Radio Arcade's engine, rules,
web assets, and Qt frontend into Ragtime's plugin directory. It uses the Python
interpreter that runs the installer, so pick one with PySide6 installed if you
want the full native desktop window. The browser fallback requires no GUI deps.

```sh
cd /storage5/dev/radio_arcade
python3 integrations/ragtime/install.py --ragtime ../ragtime
```

To build the same self-contained distribution ZIPs from source, run:

```sh
python3 scripts/build_ragtime_plugin.py --ragtime ../ragtime
python3 scripts/build_ragtime_plugin.py --ragtime ../ragtime --platform windows
```

Files are written under `dist/`, with reproducible ordering and file dates.
For deployment, use the release ZIP rather than a checkout-specific install.

Optionally specify `--config /path/to/settings.json` to install beside a
Ragtime `--config` file, or `--to /path/to/plugin/directory` for a test
installation. No extra Data2G host connection or standalone Radio Arcade
process is required.

Open Ragtime **Settings > Plugins**, enable **Radio Arcade**, and restart the
plugin if already running. On current Ragtime `main`, use Settings > Plugins'
**Install plugin...** or the installer above. `ragtime --plugin
/path/to/installed/radio-arcade` temporarily runs a development plugin
without enabling the installed copy. Game history is kept in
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
Tic-tac-toe and Connect Four boards send moves only on a deliberate click on
an available square/column during the player's turn. Ragtime owns
PTT, airtime scheduling, and connection/session state; the game window uses
the same Radio Arcade engine, not a second KISS socket.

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

## Capabilities

- Native Ragtime tabs: Games lobby, invitation acceptance, per-table chat,
  readiness/sync/status actions, and mouse-driven Tic-tac-toe and Connect Four.
- Existing full desktop/browser game UI remains available for advanced games,
  preserving their specialized controls without duplicating their rules.
- Ragtime callsign menu: open game lobby, invite to six installed games, ask the
  operator to start a Ragtime ragchew.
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
- Data2G Hand and Arcade's legacy Hand player discovery are disabled on this
  transport. Basic App-record game invitations and classic CQ work.
- Ragtime may hold or reject traffic for budget, operator-presence, host, or
  safety conditions. A send marked *transmitted* is not necessarily received.
  Radio Arcade retains its own application-level ACK/commit and sync logic.
- A lost fragment on D2G requires Radio Arcade's normal retry/recovery; Ragtime
  sealed App sends are not enabled by default to avoid unbounded repair airtime.
- Browser UI listens only on 127.0.0.1 and checks Origin/Host headers for POSTs;
  its local JSON API has no authentication, so do not tunnel or publish its port.
- Radio Arcade packets are readable over the air. No secrets or hidden hands.
- Installation and RF use are opt-in. No radio keying occurs in local unit tests.
