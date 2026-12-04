"""Launch an optional packaged Radio Arcade window against Ragtime's engine.

The companion is display-only infrastructure. All game actions still go through
Ragtime's existing localhost controller and airtime/transport gating.
"""
from __future__ import annotations

import os
from pathlib import Path
import stat
import subprocess
import sys
from urllib.parse import urlsplit


def companion_filename(platform: str) -> str:
    if platform == 'darwin':
        return 'companion/RadioArcadeViewer.app/Contents/MacOS/RadioArcadeViewer'
    if platform == 'win32':
        return 'companion/RadioArcadeViewer.exe'
    return 'companion/RadioArcadeViewer'


def installed_plugin_root(package_file: str) -> Path:
    """Find plugin folder even inside a PyInstaller one-file extraction."""
    if getattr(sys, 'frozen', False):
        # Installed as PLUGIN/runtime/RadioArcadePlugin(.exe)
        return Path(sys.executable).resolve().parent.parent
    return Path(package_file).resolve().parents[1]


def bundled_companion(plugin_dir: Path, platform: str = sys.platform) -> Path | None:
    root = Path(plugin_dir).resolve()
    candidate = root / companion_filename(platform)
    # A path inside the plugin folder only; never follow an externally pointed
    # executable symlink shipped in an archive or planted in an install folder.
    if candidate.is_symlink() or not candidate.is_file():
        return None
    try:
        candidate.resolve().relative_to(root)
    except ValueError:
        return None
    return candidate


def launch_companion(plugin_dir: Path, url: str, *, platform: str = sys.platform,
                     popen=subprocess.Popen) -> bool:
    from .companion_url import local_game_url
    validated = local_game_url(url)
    exe = bundled_companion(plugin_dir, platform)
    if exe is None:
        return False
    if platform != 'win32' and not os.access(exe, os.X_OK):
        # Some zip installers do not preserve the Unix executable bit.
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    popen([str(exe), '--url', validated], cwd=str(Path(plugin_dir).resolve()),
          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
          stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True)
    return True
