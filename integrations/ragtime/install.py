#!/usr/bin/env python3
"""Optional CLI installer for the self-contained Radio Arcade Ragtime plugin.

The preferred source install uses Ragtime's own Settings > Plugins >
Install plugin... UI with this folder's plugin.json. This helper is only
for scripting or installations with a custom Ragtime config location.
No Ragtime source checkout or external Python package is required.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def plugins_dir(config: Path | None = None) -> Path:
    if config is not None:
        return Path(str(config.resolve()) + ".plugins")
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home()) / "Ragtime" / "plugins"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Ragtime" / "plugins"
    xdg = Path(os.environ.get("XDG_DATA_HOME", "~/.local/share")).expanduser()
    if not xdg.is_absolute():
        xdg = Path.home() / ".local" / "share"
    return xdg / "ragtime" / "plugins"


def install(ragtime: Path | None = None, config: Path | None = None,
            to: Path | None = None) -> Path:
    """Install the exact contents that Ragtime's Plugins UI would copy.

    `ragtime` is accepted for compatibility with earlier CLI invocations.
    Source dependencies are checked in, so no Ragtime checkout is needed.
    """
    _ = ragtime
    manifest = json.loads((HERE / "plugin.json").read_text(encoding="utf-8"))
    if manifest.get("id") != "radio-arcade":
        raise ValueError("Unexpected plugin ID")
    for directory in ("ragtime_plugin", "radio_arcade"):
        if not (HERE / directory / "__init__.py").is_file():
            raise FileNotFoundError(f"Source checkout missing bundled {directory}/")
    destination_root = (to or plugins_dir(config)).resolve()
    destination_root.mkdir(parents=True, exist_ok=True)
    destination = destination_root / manifest["id"]
    if destination == HERE.resolve():
        raise ValueError("Already installing from this plugin directory")

    stage = destination_root / ".radio-arcade.installing"
    backup = destination_root / ".radio-arcade.old"
    if stage.exists():
        shutil.rmtree(stage)
    if backup.exists():
        raise ValueError(f"Refusing to replace plugin with an unrecovered backup at {backup}")

    shutil.copytree(HERE, stage, ignore=shutil.ignore_patterns(
        "__pycache__", "*.pyc", "*.pyo", "*.log", ".git", ".pytest_cache"))
    manifest["run"] = [sys.executable, "main.py"]
    try:
        revision = subprocess.check_output(
            ["git", "-C", str(HERE), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL, text=True).strip()
        if len(revision) == 40:
            manifest["commit"] = revision
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    (stage / "plugin.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    replaced = False
    try:
        if destination.exists():
            destination.replace(backup)
            replaced = True
        stage.replace(destination)
    except OSError:
        if replaced and backup.exists() and not destination.exists():
            backup.replace(destination)
        raise
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    if replaced:
        shutil.rmtree(backup)
    return destination


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ragtime", type=Path,
                    help="legacy option (no longer needed; source plugin bundles SDK)")
    ap.add_argument("--config", type=Path, help="install beside a specific Ragtime --config file")
    ap.add_argument("--to", type=Path, help="install to a custom Ragtime plugins directory")
    args = ap.parse_args(argv)
    try:
        destination = install(args.ragtime, args.config, args.to)
    except (OSError, ValueError) as exc:
        ap.exit(1, f"Radio Arcade installation failed: {exc}\n")
    print("Installed Radio Arcade App 1 at", destination)
    print("Enable it in Ragtime Settings > Plugins. Newly installed plugins start disabled.")
    print("Interpreter:", sys.executable)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
