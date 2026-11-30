#!/usr/bin/env python3
"""Maintain a Ragtime-installable source folder.

Ragtime's Settings > Plugins > Install plugin... copies the folder that
contains plugin.json. The checked-in integrations/ragtime/ folder therefore
must carry the engine AND Ragtime's Python SDK beside its entry point.

Run after changes to radio_arcade/:
    python3 scripts/sync_ragtime_plugin.py

Check in CI or before a release:
    python3 scripts/sync_ragtime_plugin.py --check

To update the vendored, MIT-licensed SDK explicitly:
    python3 scripts/sync_ragtime_plugin.py --sdk /path/to/ragtime
"""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys

try:
    from scripts.build_ragtime_plugin import ROOT, PLUGIN, source_files
except ModuleNotFoundError:
    # Also work when executed as python3 scripts/sync_ragtime_plugin.py.
    from build_ragtime_plugin import ROOT, PLUGIN, source_files


def compare_folder(source: Path, target: Path) -> tuple[list[str], list[str], list[str]]:
    """Return missing, changed and extra relative file paths."""
    expected = {rel.as_posix(): path for rel, path in source_files(source)}
    found = {rel.as_posix(): path for rel, path in source_files(target)} if target.is_dir() else {}
    missing = sorted(expected.keys() - found.keys())
    extra = sorted(found.keys() - expected.keys())
    changed = sorted(name for name in expected.keys() & found.keys()
                     if expected[name].read_bytes() != found[name].read_bytes())
    return missing, changed, extra


def sync_folder(source: Path, target: Path, *, check: bool) -> None:
    missing, changed, extra = compare_folder(source, target)
    if check:
        if missing or changed or extra:
            details = "\n".join(
                f"  {label}: {file}" for label, files
                in (("missing", missing), ("changed", changed), ("extra", extra))
                for file in files
            )
            raise ValueError(
                f"{target} is out of sync with {source}. "
                f"Run python3 scripts/sync_ragtime_plugin.py\n{details}"
            )
        print(f"PASS: {target} matches {source}")
        return
    target.mkdir(parents=True, exist_ok=True)
    for rel, path in source_files(source):
        destination = target / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists() or destination.read_bytes() != path.read_bytes():
            shutil.copy2(path, destination)
    for rel in extra:
        (target / rel).unlink()
    for path in sorted(target.rglob("*"), reverse=True):
        if path.is_dir() and not path.is_symlink():
            try:
                path.rmdir()
            except OSError:
                pass
    print(f"Synced {target}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify without writing")
    parser.add_argument("--sdk", type=Path, metavar="RAGTIME_CHECKOUT",
                        help="update vendored Ragtime Python SDK and its license")
    args = parser.parse_args(argv)
    try:
        sync_folder(ROOT / "radio_arcade", PLUGIN / "radio_arcade", check=args.check)
        # The installed source folder must carry the engine's license as well.
        own_license = ROOT / "LICENSE"
        plugin_license = PLUGIN / "LICENSE"
        if args.check:
            if not plugin_license.is_file() or plugin_license.read_bytes() != own_license.read_bytes():
                raise ValueError("integrations/ragtime/LICENSE is out of sync with root LICENSE")
        else:
            shutil.copy2(own_license, plugin_license)
        if args.sdk:
            sdk = args.sdk.resolve() / "plugins" / "python" / "ragtime_plugin"
            license_file = args.sdk.resolve() / "LICENSE"
            if not (sdk / "__init__.py").is_file() or not license_file.is_file():
                raise ValueError(f"Not a Ragtime checkout with Python SDK: {args.sdk}")
            sync_folder(sdk, PLUGIN / "ragtime_plugin", check=args.check)
            license_dest = PLUGIN / "LICENSE-RAGTIME-SDK"
            if args.check:
                if not license_dest.is_file() or license_dest.read_bytes() != license_file.read_bytes():
                    raise ValueError("LICENSE-RAGTIME-SDK does not match the Ragtime checkout")
            else:
                shutil.copy2(license_file, license_dest)
        if not (PLUGIN / "ragtime_plugin" / "__init__.py").is_file() or not (
                PLUGIN / "LICENSE-RAGTIME-SDK").is_file():
            raise ValueError(
                "Ragtime SDK missing: run scripts/sync_ragtime_plugin.py --sdk ../ragtime"
            )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Source plugin sync failed: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
