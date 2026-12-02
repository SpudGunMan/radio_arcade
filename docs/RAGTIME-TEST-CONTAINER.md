# Ragtime + Radio Arcade browser UI test bench

This test bench uses simulated Data2G traffic only. It does **not** access a
radio, the real KISS server, or a transmit-capable rig. It runs beside the
existing Radio Arcade noVNC desktop on port 6082, without replacing that
container.

## Open the test frontends

- **Ragtime with the live Radio Arcade plugin:**
  `http://10.168.1.109:6092/vnc.html?autoconnect=1&resize=scale`
- **Radio Arcade web app, local practice mode:**
  `http://10.168.1.109:8766/`

Two Ragtime windows start on the same noVNC desktop, **AG7SU** (host A,
loopback 8100/8300) and **N0AAA** (host B, loopback 8110/8310), connected
through `ragtime_fake_air`. Each has its own `--config` and plugin data folder,
so you can invite, accept, and take turns from both sides. Both load the *live*
feature-branch plugin through Ragtime's `--plugin` flag, enabled for that run.
`RAGTIME_ARCADE_NATIVE_FOCUS=1` opens the Arcade native lobby. The simulated
stations never contact physical radios or transmit RF. Switch Ragtime windows
using the desktop/window manager if they overlap.

The web app is an **independent** local practice session (callsign PLAYER), not
a view of Ragtime's plugin state. Both services mount the working tree
read-only, and each stores writable local practice data in its own Docker
named volume. The browser app uses port 8766; the pre-existing desktop stays
on 6082. Changes to Python modules on disk require restarting the respective
service to refresh the in-process plugin (HTML/CSS/JS refresh via reloading the
web page).

```bash
cd /storage5/dev/radio-arcade-new-games
docker compose -f compose.ragtime-test.yaml up -d --no-build
docker compose -f compose.ragtime-test.yaml ps
docker compose -f compose.ragtime-test.yaml logs -f ragtime
# To reload the Python plugin after edits:
docker compose -f compose.ragtime-test.yaml restart ragtime
# To stop without deleting practice data:
docker compose -f compose.ragtime-test.yaml down
```

The local image `ragtime-pixelqso-ux:local` contains the Debian-native wxGTK
build prerequisites. The startup script builds Ragtime and the fake-air
simulator from the read-only `/home/tyler/dev/ragtime` checkout, into a
persistent `ragtime-build` volume. `RAGTIME_WERROR=OFF` is needed to compile
this upstream source on the container's older GCC 12 toolchain.

Both noVNC and the practice web app are **unauthenticated HTTP** and are bound
only to the test host's LAN address `10.168.1.109`, not to `0.0.0.0`. Do not
forward these ports to the public Internet. Change `RAGTIME_TEST_BIND`,
`RAGTIME_TEST_VNC_PORT`, or `RAGTIME_TEST_WEB_PORT` when necessary. The first
three variables are read by the Compose file.
