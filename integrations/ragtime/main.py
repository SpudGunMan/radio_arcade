#!/usr/bin/env python3
"""Ragtime App 1 entrypoint; installed with Ragtime's Python SDK."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
INSTALL_URL = "https://github.com/tcarwash/radio_arcade/releases/latest"


def incomplete_install(missing):
    return SystemExit(
        "Radio Arcade plugin installation is incomplete (missing %s).\n"
        "Download the Radio Arcade plugin ZIP for your operating system from:\n"
        "%s\n"
        "In Ragtime choose Settings > Plugins > Install plugin... and select "
        "integrations/ragtime/plugin.json from a current source checkout, "
        "or the complete release ZIP.\n"
        "The installed radio-arcade folder must include both ragtime_plugin/ "
        "and radio_arcade/." % (missing, INSTALL_URL)
    )


try:
    from ragtime_plugin import Plugin
except ModuleNotFoundError as exc:
    if exc.name == "ragtime_plugin":
        raise incomplete_install("ragtime_plugin/") from exc
    raise

try:
    from radio_arcade.ragtime_integration import RagtimeArcade
except Exception as exc:
    # The macOS Ragtime plugin is launched via `python3`, which need not be
    # the Python installed or reported in the user's interactive Terminal.
    # Diagnostics go to stderr, NEVER the JSON-RPC stdout protocol stream.
    print("Radio Arcade plugin startup failed: Python %s (%s); %s: %s" % (
        sys.version.split()[0], sys.executable, type(exc).__name__, exc),
        file=sys.stderr, flush=True)
    if not isinstance(exc, ModuleNotFoundError):
        raise
    if exc.name == "radio_arcade":
        raise incomplete_install("radio_arcade/") from exc
    raise


def main():
    plugin = Plugin(app=1, name="Radio Arcade", version="0.4.0", max_data=240)
    bridge = RagtimeArcade(plugin)
    # Explicitly opt in only for the no-RF two-station bench. Normal Ragtime
    # starts with the game window hidden until the operator chooses it.
    if os.environ.get("RAGTIME_ARCADE_AUTO_SHOW") == "1":
        plugin.on_ready(lambda: plugin.after(0.5, bridge.raise_full_window))
    if os.environ.get("RAGTIME_ARCADE_NATIVE_FOCUS") == "1":
        plugin.on_ready(lambda: plugin.after(0.5, bridge.tabs.show_lobby))
    # The plugin's stdout belongs to JSON-RPC. Do not print to it.
    if sys.platform in ("win32", "darwin") or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        try:
            from PySide6.QtWidgets import QApplication
            app = QApplication([sys.argv[0]])
            app.setApplicationName("Radio Arcade (Ragtime)")
            bridge.attach_qt(app)
            app.exec()
            return 1 if plugin.failed else 0
        except ImportError:
            plugin.log("PySide6 not installed; browser-only UI active (Python %s, %s)." % (
                sys.version.split()[0], sys.executable))
    return plugin.run()


if __name__ == "__main__":
    sys.exit(main())
