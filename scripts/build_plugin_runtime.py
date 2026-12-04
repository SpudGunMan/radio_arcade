#!/usr/bin/env python3
"""Freeze the Ragtime plugin backend, removing the system-Python prerequisite.

Build with PyInstaller on the *target OS*. stdout remains Ragtime's JSON-RPC
protocol stream. The browser/native tabs work without PySide6. The separate
companion viewer supplies optional Qt without polluting Ragtime's interpreter.
"""
from __future__ import annotations
import argparse
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PLUGIN=ROOT/'integrations'/'ragtime'


def command(output:Path):
    return [sys.executable,'-m','PyInstaller','--clean','--noconfirm',
        '--onefile','--console','--name','RadioArcadePlugin',
        '--distpath',str(output),'--workpath',str(ROOT/'build'/'plugin-runtime'),
        '--specpath',str(ROOT/'build'/'plugin-runtime'),
        '--paths',str(PLUGIN),
        '--collect-submodules','radio_arcade',
        '--collect-submodules','ragtime_plugin',
        '--collect-data','radio_arcade',
        '--exclude-module','PySide6',
        str(PLUGIN/'main.py')]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output-dir',type=Path,default=ROOT/'dist'/'plugin-runtime')
    p.add_argument('--print-command',action='store_true')
    args=p.parse_args()
    cmd=command(args.output_dir.resolve())
    if args.print_command:
        print(' '.join(cmd));return
    subprocess.run(cmd,check=True,cwd=ROOT)
    exe=args.output_dir/('RadioArcadePlugin.exe' if sys.platform=='win32' else 'RadioArcadePlugin')
    if not exe.is_file():raise RuntimeError('PyInstaller did not produce the plugin runtime')
    print('Built self-contained plugin runtime:',exe,exe.stat().st_size,'bytes')

if __name__=='__main__':main()
