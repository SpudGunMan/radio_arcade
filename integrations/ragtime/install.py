#!/usr/bin/env python3
"""Install the self-contained Radio Arcade plugin using Ragtime's API v1 SDK.

No external radio access or Python package installation is required; the
plugin keeps a local copy of Radio Arcade and Ragtime's Python SDK. Optional
PySide6 must be available in the interpreter used to run this installer for
native Qt; the browser interface works with Python's standard library.
"""
from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
import shutil
import sys


def install(ragtime: Path, config: Path | None = None, to: Path | None = None) -> Path:
    here = Path(__file__).resolve().parent
    source = here.parents[1]
    sdk_installer = ragtime / "plugins" / "python" / "install.py"
    if not sdk_installer.is_file():
        raise FileNotFoundError("Ragtime's plugin API v1 Python installer was not found: " + str(sdk_installer))
    spec = importlib.util.spec_from_file_location("_ragtime_python_install", sdk_installer)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load Ragtime's Python plugin installer")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    destination_root = to or Path(module.plugins_dir(str(config) if config else None))
    destination_root.mkdir(parents=True, exist_ok=True)
    manifest, destination = module.install(str(here), str(destination_root))
    destination = Path(destination)
    # Use the same interpreter for SDK, Radio Arcade, and optional PySide6.
    # Avoid requiring a project-specific editable pip install or PYTHONPATH.
    shutil.copytree(source / "radio_arcade", destination / "radio_arcade",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".pytest_cache"))
    return destination


def main():
    here = Path(__file__).resolve()
    ap = argparse.ArgumentParser(description="Install Ragtime's Radio Arcade App 1 plugin")
    ap.add_argument("--ragtime", type=Path, default=here.parents[3] / "ragtime",
                    help="path to Ragtime source checkout (must contain plugins/python/install.py)")
    ap.add_argument("--config", type=Path, help="install next to a specific Ragtime --config file")
    ap.add_argument("--to", type=Path, help="install to a custom Ragtime plugins directory")
    args = ap.parse_args()
    try:
        destination = install(args.ragtime.resolve(), args.config, args.to)
    except (OSError, ValueError, RuntimeError) as exc:
        ap.exit(1, "Radio Arcade installation failed: %s\n" % exc)
    print("Installed Radio Arcade App 1 at", destination)
    print("Enable it in Ragtime Settings > Plugins. Newly installed plugins start disabled.")
    print("Interpreter:", sys.executable)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
