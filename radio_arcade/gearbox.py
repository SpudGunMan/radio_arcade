"""Standalone Data2G gearbox, ported from Ragtime's Submode Map algorithm.

Source: Ragtime core/src/gearbox/Gearbox.cpp and tools/gearbox/gearbox_ladder.py.
The input is the Data2G mode_thresholds/Submode Map JSON: name ->
{hz,mod,bps,th:{awgn,mpg,mpp,mpd}}. No guessed modes or RF commands.
"""
from __future__ import annotations
import json
import math
import re
from pathlib import Path

WIDTHS=(200,500,1200,2400)
PATHS={'awgn':'Calm','mpg':'Good','mpp':'Poor','mpd':'Disturbed'}
MODE_RE=re.compile(r'[a-z0-9][a-z0-9/-]{0,63}\Z')


def valid_mode(name):
    name=str(name or '').strip().lower()
    if not MODE_RE.fullmatch(name) or 'ack-' in name:
        raise ValueError('Select a valid Data2G broadcast mode (not an ACK control mode)')
    return name


def default_modes():
    """Bundled HF map from Data2G v1 MODES (65ef62d0); no modem required."""
    return parse_modes(Path(__file__).with_name("data") / "gear_mode_map.json")


def parse_modes(data):
    """Validate a Submode Map, drop ACK and unavailable threshold entries."""
    if isinstance(data,(str,bytes,Path)):
        source=Path(data)
        if source.stat().st_size>3_000_000:
            raise ValueError('Submode Map too large')
        data=json.loads(source.read_text(encoding='utf-8'))
    if not isinstance(data,dict):raise ValueError('Submode Map must be a JSON object')
    if isinstance(data.get("channels"), list) and isinstance(data.get("modes"), dict):
        channels = data["channels"]
        if not any(key in PATHS for key in channels):
            raise ValueError("This threshold file is not an HF mode map (FM channels are unsupported)")
        if not all(isinstance(key, str) for key in channels) or len(set(channels)) != len(channels):
            raise ValueError("Invalid threshold channel list")
        metadata = default_modes()
        data = {name: {**metadata[name], "th": dict(zip(channels, values))}
                for name, values in data["modes"].items()
                if name in metadata and isinstance(values, list) and len(values) == len(channels)}
    modes={}
    for name,facts in data.items():
        if not isinstance(name,str) or not isinstance(facts,dict) or 'ack-' in name:continue
        try:
            name=valid_mode(name)
            hz=int(facts['hz']);bps=float(facts['bps']);th=facts['th']
            if hz<=0 or hz>10000 or not math.isfinite(bps) or bps<=0:continue
            if not isinstance(th,dict):continue
            levels={}
            for key in PATHS:
                value=th.get(key)
                if value is not None:
                    value=float(value)
                    if math.isfinite(value) and value<99:levels[key]=value
            if levels:
                modes[name]={'hz':hz,'bps':bps,'mod':str(facts.get('mod',''))[:24],
                             'th':levels}
        except (KeyError,ValueError,TypeError,OverflowError):continue
    if not modes:raise ValueError('No usable modes with S/N thresholds in Submode Map')
    return modes


def parse_host_modes(lines):
    """Convert Data2G MODES replies using Ragtime's payload rate formula."""
    rows = {}
    channels = []
    for line in lines:
        parts = line.split()
        if not parts:
            continue
        try:
            if parts[0] == "MODE" and len(parts) == 7:
                name = valid_mode(parts[1])
                hz, payload, count = map(int, parts[2:5])
                first, last = map(float, parts[5:])
                if count > 1 and last > first and payload > 0:
                    rows[name] = {"hz": hz, "bps": 8 * payload * (count - 1) / (last - first), "th": {}}
            elif parts[0] == "CHANNELS":
                channels = parts[1:]
            elif parts[0] == "THRESHOLD" and len(parts) == len(channels) + 2 and parts[1] in rows:
                rows[parts[1]]["th"] = {k: v for k, v in zip(channels, parts[2:]) if v != "-"}
        except (ValueError, OverflowError):
            continue
    return parse_modes(rows)


def best_modes(modes,path,width):
    if path not in PATHS or width not in WIDTHS:raise ValueError('Invalid width or path')
    usable=sorted((m['th'][path],-m['bps'],name) for name,m in modes.items()
                  if m['hz']<=width and path in m['th'])
    fastest=0.0;best=[]
    for _,negative_rate,name in usable:
        if -negative_rate>fastest:
            fastest=-negative_rate;best.append(name)
    return best


def gears(modes,path,width):
    """Ragtime's 1.8x ladder and 1.3x top-gear rule."""
    best=best_modes(modes,path,width)
    if not best:return []
    selected=[best[0]]
    for name in best[1:]:
        if modes[name]['bps']>=1.8*modes[selected[-1]]['bps']:
            selected.append(name)
    if selected[-1]!=best[-1]:
        if modes[best[-1]]['bps']>=1.3*modes[selected[-1]]['bps']:
            selected.append(best[-1])
        else:selected[-1]=best[-1]
    return selected


def short_names(modes):
    """Ragtime's Calm-path letter and speed shorthand, including tie bump."""
    named=sorted(((m['th']['awgn'],-m['bps'],n) for n,m in modes.items()
                  if 'awgn' in m['th']))
    names={};taken=set()
    for snr,neg,name in named:
        rate=-neg
        speed=(str(round(rate)) if round(rate)<100 else
               str(round(rate/100))+'C' if round(rate/100)<10 else
               str(max(1,round(rate/1000)))+'k')
        start=max(0,min(25,math.floor((snr+12.5)/1.25+0.5)))
        for code in range(start,26):
            label=chr(65+code)+speed
            if label not in taken:
                names[name]=label;taken.add(label);break
    return names
