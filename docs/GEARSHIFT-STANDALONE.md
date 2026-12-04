# Standalone Radio Arcade Gearshift

This **standalone-only** selector ports Ragtime's C++ `core/src/gearbox/`
gear algorithm and Python `tools/gearbox/gearbox_ladder.py` ladder rules to
Qt. The Ragtime **plugin** continues to use Ragtime's own built-in gear
shifter; no Ragtime or Data2G source changes are required.

Open standalone Radio Arcade in **Data2G broadcast transport** and click
**⚙ Gear** on the top bar. The window is dark-themed and allows:

- Load a Data2G **Submode Map** (`mode_thresholds.json`), containing real
  spectral width, bps, modulation and `awgn` / `mpg` / `mpp` / `mpd` S/N
  thresholds; choose a maximum width of 200, 500, 1200 or 2400 Hz and Calm,
  Good, Poor or Disturbed signal path.
- View the Ragtime-style S/N-versus-speed scatter chart and its roughly
  1.8× gear ladder, select a row or plotted dot, and explicitly press
  **Apply selected mode**. The first gear is the most robust eligible mode.
- Type a Data2G mode name manually when no threshold map is available.
  This changes the modem only after the host accepts it. The user can
  always cancel without any radio action.

The standalone client sends `BCAST MODE <port> <mode>` on its existing Data2G
command socket with a synchronized ACK. It **does not** transmit RF by
opening the window or changing a selection, and does not alter the on-air
payload format or Ragtime framing. No automatic gear selection or live
S/N-derived recommendations are claimed; the current Data2G host has not
implemented a standard MODES metadata response. The threshold map is an
optional local file, **not** downloaded or generated from unsupported data.

# macOS Ragtime Python compatibility

The macOS release ZIP starts `python3 main.py` according to `plugin.json`.
Ragtime's app launch environment may resolve this `python3` differently
from the Python reported by `python3 --version` in a user's terminal.
The plugin now records the actual `sys.executable` and version to **stderr**
if its integration import fails (never JSON-RPC stdout). The framing
`AppRecord` uses postponed annotations, and the release package is syntax
compatible with Python 3.9 and up. Backend-only and browser-only entrypoints
are tested under 3.9 and 3.14 with PySide6 imports explicitly blocked.

When debugging an actual macOS report, collect Ragtime's plugin stderr log,
including the **exact exception**, Python executable and version. Successful
3.14 Linux imports alone do not rule out a different macOS-specific failure.
The optional full Qt UI needs a separately installed compatible PySide6, but
the built-in native tab/browser fallback does **not** require PySide6.
