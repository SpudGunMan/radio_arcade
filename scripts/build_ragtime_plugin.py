#!/usr/bin/env python3
"""Build a self-contained, Ragtime Settings > Plugins-installable ZIP.

Run from anywhere:
    python3 scripts/build_ragtime_plugin.py --ragtime ../ragtime

The resulting archive has exactly one top-level folder, radio-arcade/, with
plugin.json, its Python entry point, Radio Arcade, and Ragtime's Python SDK.
No executable from the builder's machine is baked into the release.

Ragtime's SDK is redistributed under its MIT license.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "integrations" / "ragtime"
EXCLUDE_DIRS = {"__pycache__", ".git", ".pytest_cache", "tests", "test"}
EXCLUDE_EXT = {".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".log"}
PYTHON_COMMANDS = {"unix": ["python3", "main.py"], "windows": ["py", "-3", "main.py"]}


def git_revision(path: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(path), "rev-parse", "HEAD"], text=True
    ).strip()


def source_files(root: Path):
    """Collect module files, but not caches, local state, or symlinks."""
    if not root.is_dir():
        raise FileNotFoundError(root)
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Refusing symlink in release archive: {path}")
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(part.startswith(".") or part in EXCLUDE_DIRS for part in relative.parts):
            continue
        if path.suffix in EXCLUDE_EXT:
            continue
        yield relative, path


def output_archive(ragtime: Path, output: Path | None, platform: str) -> Path:
    sdk = ragtime / "plugins" / "python" / "ragtime_plugin"
    if not (sdk / "__init__.py").is_file():
        raise FileNotFoundError(f"Ragtime Python SDK missing: {sdk}")
    if not (ragtime / "LICENSE").is_file():
        raise FileNotFoundError(f"Ragtime MIT license missing: {ragtime / 'LICENSE'}")
    manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
    if manifest.get("id") != "radio-arcade" or manifest.get("app") != 1 or manifest.get("api") != 1:
        raise ValueError("Unexpected Ragtime plugin manifest")
    commit = git_revision(ROOT)
    manifest["commit"] = commit
    manifest["run"] = PYTHON_COMMANDS[platform]
    out = output or ROOT / "dist" / (
        "radio-arcade-ragtime-" + str(manifest["version"]) +
        ("-windows" if platform == "windows" else "") + ".zip"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    entries = {
        "radio-arcade/plugin.json": (json.dumps(manifest, indent=2) + "\n").encode("utf-8"),
        "radio-arcade/main.py": (PLUGIN / "main.py").read_bytes(),
        "radio-arcade/README.md": (PLUGIN / "README.md").read_bytes(),
        "radio-arcade/LICENSE": (ROOT / "LICENSE").read_bytes(),
        "radio-arcade/LICENSE-RAGTIME-SDK": (ragtime / "LICENSE").read_bytes(),
    }
    for folder, name in ((ROOT / "radio_arcade", "radio_arcade"),
                         (sdk, "ragtime_plugin")):
        for rel, path in source_files(folder):
            key = (PurePosixPath("radio-arcade") / name / PurePosixPath(rel.as_posix())).as_posix()
            if key in entries:
                raise ValueError(f"Duplicate archive member: {key}")
            entries[key] = path.read_bytes()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name in sorted(entries):
            member = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            member.compress_type = zipfile.ZIP_DEFLATED
            member.external_attr = 0o100644 << 16
            zf.writestr(member, entries[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(out) as zf:
        if zf.testzip() is not None:
            raise ValueError("ZIP integrity check failed")
        for must in ("radio-arcade/plugin.json", "radio-arcade/main.py",
                     "radio-arcade/radio_arcade/service.py",
                     "radio-arcade/radio_arcade/ragtime_tabs.py",
                     "radio-arcade/ragtime_plugin/ui.py",
                     "radio-arcade/ragtime_plugin/plugin.py"):
            if must not in zf.namelist():
                raise ValueError(f"Missing bundled file: {must}")
    print(f"Built {out} ({out.stat().st_size:,} bytes, {len(entries)} files)")
    print(f"Radio Arcade {manifest['version']} @ {commit[:7]} · Ragtime SDK from {git_revision(ragtime)[:7]}")
    print("Install: Ragtime > Settings > Plugins > Install plugin... > select ZIP")
    if platform == "windows":
        print("Windows archive requires the Python Launcher 'py' (Python 3.10+).")
    else:
        print("Archive requires Python 3.10+ available as 'python3'.")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ragtime", type=Path, default=ROOT.parent / "ragtime",
                        help="checkout of Ragtime with plugins/python/ragtime_plugin")
    parser.add_argument("--output", type=Path, help="destination .zip")
    parser.add_argument("--platform", choices=tuple(PYTHON_COMMANDS), default="unix",
                        help="Python launcher used by the target platform")
    args = parser.parse_args(argv)
    try:
        output_archive(args.ragtime.resolve(), args.output, args.platform)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Cannot package Radio Arcade Ragtime plugin: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
