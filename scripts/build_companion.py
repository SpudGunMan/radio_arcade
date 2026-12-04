#!/usr/bin/env python3
"""Build Radio Arcade's self-contained native window on the current OS.

Requires PyInstaller on Linux/Windows; uses system Swift+WebKit on macOS.
Produces a small platform-native webview/desktop-browser launcher. It cannot
independently key a radio or start a second game engine.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def command(output: Path):
    if sys.platform == 'darwin':
        return ['swiftc','-O','-framework','Cocoa','-framework','WebKit',
                str(ROOT/'scripts'/'native'/'macos'/'RadioArcadeViewer.swift'),
                '-o',str(output/'RadioArcadeViewer')]
    return [sys.executable,'-m','PyInstaller','--clean','--noconfirm',
            '--onefile','--windowed','--name','RadioArcadeViewer',
            '--distpath',str(output),'--workpath',str(ROOT/'build'/'companion'),
            '--specpath',str(ROOT/'build'/'companion'),
            '--paths',str(ROOT/'radio_arcade'),
            str(ROOT/'scripts'/'browser_companion.py')]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output-dir',type=Path,default=ROOT/'dist'/'companion')
    p.add_argument('--print-command',action='store_true')
    args=p.parse_args()
    cmd=command(args.output_dir.resolve())
    if args.print_command:
        print(' '.join(cmd));return
    args.output_dir.mkdir(parents=True,exist_ok=True)
    subprocess.run(cmd,check=True,cwd=ROOT)
    exe=args.output_dir/('RadioArcadeViewer.exe' if sys.platform=='win32' else 'RadioArcadeViewer')
    if not exe.is_file():
        raise RuntimeError('PyInstaller did not produce a native executable')
    print('Built native companion:',exe,exe.stat().st_size,'bytes')


if __name__=='__main__':main()
