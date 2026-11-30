# Radio Arcade for Ragtime

Ragtime plugin API v1, **App number 1**. Ragtime alone owns Data2G, the
radio, PTT, CW identification, gear, budgets and whether the plugin may send.

This plugin uses the existing Radio Arcade v6 game engine and Qt desktop
interface. If PySide6 or a graphical display is unavailable, it serves the
existing Radio Arcade browser UI on an ephemeral localhost port and opens it
from Ragtime's **Open Radio Arcade** command. It never opens Data2G itself.

## Install (working tree)

The installer copies the Ragtime Python SDK and Radio Arcade's engine, rules,
web assets, and Qt frontend into Ragtime's plugin directory. It uses the Python
interpreter that runs the installer, so pick one with PySide6 installed if you
want the full native desktop window. The browser fallback requires no GUI deps.

```sh
cd /storage5/dev/radio_arcade
python3 integrations/ragtime/install.py --ragtime ../ragtime
```

Optionally specify `--config /path/to/settings.json` to install beside a
Ragtime `--config` file, or `--to /path/to/plugin/directory` for a test
installation. No extra Data2G host connection or standalone Radio Arcade
process is required.

Open Ragtime **Settings > Plugins**, enable **Radio Arcade**, and restart the
plugin if already running. On the `dev/extensibility` Ragtime branch, `ragtime
--plugin /path/to/installed/radio-arcade` also runs a temporary enabled plugin
for development.

Ragtime currently implements API v1 on `dev/extensibility`; until it merges to
`main`, run the plugin against that branch's Ragtime build. Game history is
kept in `RAGTIME_DATA_DIR`, separate from standalone Radio Arcade.

## No-RF verification

From the Radio Arcade checkout, with Ragtime's SDK on the import path:

```sh
PYTHONPATH=../ragtime/plugins/python:. python3 -m unittest discover -s tests \
  -p test_ragtime_integration.py -v
```

The tests pair two `FakeRagtime` stations to exchange invitations, moves,
ACKs, and chat without a rig, audio device, or Data2G host. A smoke test of
an installed plugin may also exercise its JSON-RPC hello and shutdown over
pipes. A real-radio field test remains separate and opt-in.

## Capabilities

- Ragtime callsign menu: open window, invite to six installed games, ask the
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
