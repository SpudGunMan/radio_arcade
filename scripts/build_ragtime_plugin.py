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
PYTHON_COMMANDS = {"unix": ["python3", "main.py"],
                   "macos": ["python3", "main.py"],
                   "windows": ["py", "-3", "main.py"]}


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


def output_archive(output: Path | None, platform: str, ragtime: Path | None = None,
                   companion_binary: Path | None = None,
                   runtime_binary: Path | None = None) -> Path:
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
    executable_entries = set()
    if runtime_binary is not None:
        runtime_binary = Path(runtime_binary)
        if (runtime_binary.is_symlink() or not runtime_binary.is_file()
                or not 1_000_000 <= runtime_binary.stat().st_size <= 350_000_000):
            raise ValueError('Plugin runtime must be a self-contained regular executable (1–350 MB)')
        exe_name = 'RadioArcadePlugin.exe' if platform=='windows' else 'RadioArcadePlugin'
        relative = 'runtime/' + exe_name
        binary_path = 'radio-arcade/' + relative
        entries[binary_path] = runtime_binary.read_bytes()
        executable_entries.add(binary_path)
        # Ragtime's wxZipInputStream unpacker does not retain executable bits.
        # Run through the platform shell once to chmod the trusted packaged
        # backend binary, then replace the shell using exec. No user data is
        # interpolated into this static command.
        manifest['run'] = (['sh','-c',
            'chmod u+x runtime/RadioArcadePlugin && exec ./runtime/RadioArcadePlugin']
            if platform!='windows' else [relative.replace('/', '\\')])
        manifest['python_runtime'] = 'bundled'
        entries['radio-arcade/plugin.json'] = (json.dumps(manifest,indent=2)+'\n').encode('utf-8')
    if companion_binary is not None:
        # Keep the packaging script runnable from scripts/ without project
        # editable installation or PYTHONPATH.
        companion_binary = Path(companion_binary)
        # Swift's native WebKit/Cocoa binary links the OS frameworks and can
        # be smaller than one megabyte. The Linux/Windows frozen launchers
        # embed Python and must be much larger.
        minimum = 30_000 if platform == 'macos' else 1_000_000
        if (companion_binary.is_symlink() or not companion_binary.is_file()
                or not minimum <= companion_binary.stat().st_size <= 550_000_000):
            raise ValueError('Companion must be a regular executable (%d–550 MB)' % minimum)
        relative = ('companion/RadioArcadeViewer.app/Contents/MacOS/RadioArcadeViewer'
                    if platform == 'macos' else
                    'companion/RadioArcadeViewer.exe' if platform == 'windows'
                    else 'companion/RadioArcadeViewer')
        name = 'radio-arcade/' + relative
        entries[name] = companion_binary.read_bytes()
        executable_entries.add(name)
        manifest['companion'] = {'type': 'local-web-viewer', 'path': relative,
                                 'owns_radio': False, 'requires_python': False}
        entries["radio-arcade/plugin.json"] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
        if platform == 'macos':
            # Minimal app bundle, independently signed/notarized by downstream
            # release tooling when developer credentials are available.
            plist = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>CFBundleExecutable</key><string>RadioArcadeViewer</string>
<key>CFBundleIdentifier</key><string>com.ag7su.radioarcade.viewer</string>
<key>CFBundleName</key><string>Radio Arcade</string><key>CFBundlePackageType</key><string>APPL</string>
<key>NSHighResolutionCapable</key><true/></dict></plist>"""
            entries['radio-arcade/companion/RadioArcadeViewer.app/Contents/Info.plist'] = plist.encode('utf-8')

    # Ragtime's in-app wxWidgets installer hard-limits uncompressed ZIP input
    # to 200 MiB; reject anything it cannot install instead of shipping it.
    uncompressed = sum(len(content) for content in entries.values())
    if uncompressed > 200 * 1024 * 1024:
        raise ValueError('Ragtime ZIP exceeds 200 MiB install limit (%d bytes)' % uncompressed)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for name in sorted(entries):
            member = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            member.compress_type = zipfile.ZIP_DEFLATED
            member.external_attr = (0o100755 if name in executable_entries else 0o100644) << 16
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
    if runtime_binary is not None:
        print('Plugin runtime is self-contained; no system Python or PySide6 required.')
    elif platform == 'windows':
        print("Windows source-runtime archive requires the Python Launcher 'py' (Python 3.9+).")
    else:
        print("Source-runtime archive requires Python 3.9+ available as 'python3'.")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ragtime", type=Path, default=None,
                        help="optional Ragtime checkout to validate vendored SDK against")
    parser.add_argument("--output", type=Path, help="destination .zip")
    parser.add_argument("--platform", choices=tuple(PYTHON_COMMANDS), default="unix",
                        help="Python launcher used by the target platform")
    parser.add_argument("--companion-binary", type=Path,
                        help="optional OS-native self-contained companion viewer executable")
    parser.add_argument("--runtime-binary", type=Path,
                        help="optional self-contained Ragtime plugin backend executable")
    args = parser.parse_args(argv)
    try:
        output_archive(args.output, args.platform,
                       args.ragtime.resolve() if args.ragtime else None,
                       args.companion_binary, args.runtime_binary)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Cannot package Radio Arcade Ragtime plugin: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
