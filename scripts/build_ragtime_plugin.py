#!/usr/bin/env python3
"""Package the exact source plugin folder that Ragtime's Plugins UI installs.

A checked-out integrations/ragtime/plugin.json is a complete plugin: the SDK
and Radio Arcade engine are checked in alongside it. This script archives the
same folder for users who prefer a downloadable ZIP, without requiring a
separate Ragtime checkout.

    python3 scripts/sync_ragtime_plugin.py --check
    python3 scripts/build_ragtime_plugin.py

Optionally pass --ragtime ../ragtime to ensure the vendored SDK matches that
Ragtime checkout. To update, run scripts/sync_ragtime_plugin.py --sdk ../ragtime.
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
    """Collect bundle files, not caches, local state, or symlinks."""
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


def _contents(root: Path) -> dict[str, bytes]:
    return {rel.as_posix(): path.read_bytes() for rel, path in source_files(root)}


def _assert_mirror(source: Path, target: Path, description: str) -> None:
    left = _contents(source)
    right = _contents(target)
    if left != right:
        missing = set(left) - set(right)
        changed = {name for name in left.keys() & right.keys() if left[name] != right[name]}
        extra = set(right) - set(left)
        raise ValueError(
            f"{description} is out of sync (missing {len(missing)}, "
            f"changed {len(changed)}, extra {len(extra)}). "
            "Run python3 scripts/sync_ragtime_plugin.py"
        )


def output_archive(output: Path | None, platform: str, ragtime: Path | None = None) -> Path:
    sdk = PLUGIN / "ragtime_plugin"
    engine = PLUGIN / "radio_arcade"
    if not (sdk / "__init__.py").is_file() or not (engine / "__init__.py").is_file():
        raise FileNotFoundError("Source plugin missing Ragtime SDK or Radio Arcade engine")
    for name in ("LICENSE", "LICENSE-RAGTIME-SDK", "main.py", "plugin.json"):
        if not (PLUGIN / name).is_file():
            raise FileNotFoundError(f"Source plugin missing {name}")

    _assert_mirror(ROOT / "radio_arcade", engine, "Radio Arcade source plugin")
    if (PLUGIN / "LICENSE").read_bytes() != (ROOT / "LICENSE").read_bytes():
        raise ValueError("Source plugin LICENSE differs from root LICENSE")
    if ragtime is not None:
        upstream_sdk = ragtime / "plugins" / "python" / "ragtime_plugin"
        upstream_license = ragtime / "LICENSE"
        _assert_mirror(upstream_sdk, sdk, "Vendored Ragtime Python SDK")
        if (PLUGIN / "LICENSE-RAGTIME-SDK").read_bytes() != upstream_license.read_bytes():
            raise ValueError("Vendored Ragtime SDK license differs from checkout")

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

    # This is exactly the folder Ragtime's Install plugin... copies from a
    # source checkout, plus a stamped commit and an OS-specific launcher.
    entries = {
        (PurePosixPath("radio-arcade") / PurePosixPath(rel.as_posix())).as_posix(): path.read_bytes()
        for rel, path in source_files(PLUGIN)
    }
    entries["radio-arcade/plugin.json"] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")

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
    print(f"Radio Arcade {manifest['version']} @ {commit[:7]} · bundled Ragtime Python SDK")
    print("Install: Ragtime > Settings > Plugins > Install plugin... > select ZIP")
    if platform == "windows":
        print("Windows archive requires the Python Launcher 'py' (Python 3.10+).")
    else:
        print("Archive requires Python 3.10+ available as 'python3'.")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ragtime", type=Path, default=None,
                        help="optional Ragtime checkout to validate vendored SDK against")
    parser.add_argument("--output", type=Path, help="destination .zip")
    parser.add_argument("--platform", choices=tuple(PYTHON_COMMANDS), default="unix",
                        help="Python launcher used by the target platform")
    args = parser.parse_args(argv)
    try:
        output_archive(args.output, args.platform,
                       args.ragtime.resolve() if args.ragtime else None)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Cannot package Radio Arcade Ragtime plugin: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
