#!/usr/bin/env python3
"""Persist Ragtime stream desktop geometry in the mounted state directory.

The watcher restores each application window once per process launch, then
observes operator moves/resizes and saves them every few seconds. No window
contents, titles, credentials or arbitrary commands are stored.
"""
from __future__ import annotations
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

FILE=Path(os.getenv('RADIO_ARCADE_LAYOUT_FILE','/state/arcade/window-layout.json'))
PATTERNS=(
 ('ragtime',re.compile(r'^Ragtime(?: ·|$)')),
 ('data2g',re.compile(r'^Data2G(?:$|\s)')),
 ('arcade-live-board',re.compile(r'^Radio Arcade LIVE — Broadcast')),
 ('arcade-live-games',re.compile(r'^Radio Arcade · Live Games')),
 ('arcade-client',re.compile(r'^Radio Arcade · .* · Ragtime')),
)
DEFAULTS={'ragtime':[0,0,1210,1020],'data2g':[1220,165,680,850]}


def windows():
    raw=subprocess.run(['wmctrl','-lG'],capture_output=True,text=True,timeout=3)
    if raw.returncode:return {}
    result={}
    for line in raw.stdout.splitlines():
        fields=line.split(maxsplit=7)
        if len(fields)<8:continue
        wid,desktop,x,y,w,h,host,title=fields
        for key,pattern in PATTERNS:
            if pattern.search(title):
                try:
                    geo=list(map(int,(x,y,w,h)))
                except ValueError:break
                if 200<=geo[2]<=3840 and 100<=geo[3]<=2160:
                    result[key]=(wid,geo)
                break
    return result


def load():
    try:
        data=json.loads(FILE.read_text())
        return {key:geo for key,geo in data.items()
                if key in dict(PATTERNS) and isinstance(geo,list) and len(geo)==4
                and all(isinstance(v,int) for v in geo)}
    except (OSError,ValueError,TypeError):return {}


def save(data):
    FILE.parent.mkdir(parents=True,exist_ok=True)
    tmp=FILE.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n')
    os.chmod(tmp,0o600)
    tmp.replace(FILE)


def restore(wid,geo):
    if not all(isinstance(v,int) for v in geo):return
    x,y,w,h=geo
    if not (0<=x<4000 and 0<=y<2500 and 200<=w<=3840 and 100<=h<=2160):return
    subprocess.run(['wmctrl','-ir',wid,'-b','remove,maximized_vert,maximized_horz'],
                   capture_output=True,timeout=3)
    subprocess.run(['wmctrl','-ir',wid,'-e',f'0,{x},{y},{w},{h}'],
                   capture_output=True,timeout=3)


def main():
    cached=load()
    restored=set()
    last_saved=None
    while True:
        try:
            current=windows()
            for key,(wid,geo) in current.items():
                if wid not in restored:
                    restored.add(wid)
                    target=cached.get(key) or DEFAULTS.get(key)
                    if target:
                        restore(wid,target)
            # Only save after all just-created windows have been restored;
            # don't overwrite useful saved coordinates with first-frame WM defaults.
            time.sleep(1)
            current=windows()
            for key,(_,geo) in current.items():cached[key]=geo
            snapshot=json.dumps(cached,sort_keys=True)
            if snapshot!=last_saved and cached:
                save(cached)
                last_saved=snapshot
        except (OSError,ValueError,subprocess.TimeoutExpired):
            pass
        time.sleep(3)


if __name__=='__main__':
    if '--capture-once' in sys.argv:
        saved=load()
        for key,(_,geo) in windows().items():saved[key]=geo
        save(saved)
        print('Window positions saved:',', '.join(sorted(saved)))
    else:main()
