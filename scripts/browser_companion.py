#!/usr/bin/env python3
"""Small standalone launcher that opens Radio Arcade as a browser app window.

No third-party Python modules, no Qt, no Data2G. Frozen with PyInstaller into
one native executable. Chrome/Edge's app mode gets its own uncluttered window;
other systems fall back to the user's default browser.
"""
from __future__ import annotations
import argparse
import os
import shutil
import subprocess
import sys
import webbrowser
from companion_url import local_game_url


def app_candidates(platform=None):
    platform=platform or sys.platform
    if platform=='win32':
        bases=[os.environ.get('PROGRAMFILES',''),os.environ.get('PROGRAMFILES(X86)',''),
               os.environ.get('LOCALAPPDATA','')]
        return [os.path.join(base,relative) for base in bases for relative in
                ('Microsoft\\Edge\\Application\\msedge.exe',
                 'Google\\Chrome\\Application\\chrome.exe') if base]
    return ['chromium','chromium-browser','google-chrome','microsoft-edge','brave-browser']


def launch(url):
    for binary in app_candidates():
        executable=(binary if os.path.isfile(binary) else shutil.which(binary))
        if not executable:continue
        try:
            subprocess.Popen([executable,'--app='+url],stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                             close_fds=True,start_new_session=True)
            return True
        except OSError:
            continue
    return bool(webbrowser.open(url,new=1))


def main(argv=None):
    parser=argparse.ArgumentParser(description='Radio Arcade full game window')
    parser.add_argument('--url',required=True,type=local_game_url)
    args=parser.parse_args(argv)
    if not launch(args.url):
        print('No desktop browser could be opened; use the Ragtime native Arcade tab.',
              file=sys.stderr)
        return 2
    return 0

if __name__=='__main__':sys.exit(main())
