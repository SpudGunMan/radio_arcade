#!/usr/bin/env python3
"""Freeze the independent Qt client and archive native, portable packages."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]

def build(output,suffix):
    output.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,PYTHONPATH=str(ROOT))
    args=[sys.executable,'-m','PyInstaller','--clean','--noconfirm','--onedir',
          '--windowed','--name','Radio Arcade','--paths',str(ROOT),
          '--collect-data','radio_arcade','--collect-submodules','radio_arcade.games',
          '--exclude-module','textual','--exclude-module','ragtime_plugin',
          '--distpath',str(output),'--workpath',str(ROOT/'build'/'standalone'),
          '--specpath',str(ROOT/'build'/'standalone'),str(ROOT/'scripts'/'standalone_entry.py')]
    if sys.platform=='darwin':args[args.index('--windowed'):args.index('--windowed')]=['--osx-bundle-identifier','com.ag7su.radioarcade']
    subprocess.run(args,cwd=ROOT,env=env,check=True)
    base=output/'Radio Arcade'
    exe=base/('Radio Arcade.exe' if sys.platform=='win32' else 'Radio Arcade')
    if sys.platform=='darwin':
        base=output/'Radio Arcade.app'
        exe=base/'Contents'/'MacOS'/'Radio Arcade'
    if not exe.is_file():raise RuntimeError('Standalone executable missing')
    smokeenv=dict(env,QT_QPA_PLATFORM='offscreen')
    smoke_log = output / 'standalone-smoke.log'
    smokeenv['RADIO_ARCADE_PACKAGE_SMOKE_LOG'] = str(smoke_log)
    # Windows cannot remove the smoke profile while the packaged process
    # still owns an open log file. The parent cleans it after that process exits.
    with tempfile.TemporaryDirectory(prefix='arcade-smoke-') as profile:
        smokeenv['RADIO_ARCADE_PACKAGE_SMOKE_HOME'] = profile
        try:
            subprocess.run([str(exe),'--package-smoke-test'],env=smokeenv,check=True,timeout=90)
        finally:
            if smoke_log.is_file():
                print(smoke_log.read_text(encoding='utf-8').strip(), flush=True)
    # macOS app bundles contain symlinks. ditto preserves their layout.
    dest=ROOT/'dist'/('radio-arcade-standalone-'+suffix)
    dest.parent.mkdir(parents=True,exist_ok=True)
    if sys.platform=='darwin':
        subprocess.run(['ditto','-c','-k','--sequesterRsrc','--keepParent',str(base),str(dest)+'.zip'],check=True)
    else:shutil.make_archive(str(dest),'zip',root_dir=output,base_dir=base.name)
    print('Packaged',str(dest)+'.zip')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--suffix',required=True)
    p.add_argument('--output-dir',type=Path,default=ROOT/'dist'/'standalone')
    args=p.parse_args()
    build(args.output_dir.resolve(),args.suffix)
