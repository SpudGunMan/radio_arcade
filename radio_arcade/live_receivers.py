"""Local receiver provenance and planned switch status, never RF assertions.

Only the receiver-side process may supply these values.  A player cannot
encode an SDR identity into the one-way game packet.
"""
from __future__ import annotations
import json
import math
import re
import time
from pathlib import Path

# Amateur-band labels are for UI grouping, not transmit authorization.
BANDS_KHZ = ((1800,2000,'160m'), (3500,4000,'80m'), (5330,5410,'60m'),
             (7000,7300,'40m'), (10100,10150,'30m'), (14000,14350,'20m'),
             (18068,18168,'17m'), (21000,21450,'15m'), (24890,24990,'12m'),
             (28000,29700,'10m'), (50000,54000,'6m'), (144000,148000,'2m'),
             (222000,225000,'1.25m'), (420000,450000,'70cm'))


def band_of(frequency_khz):
    if isinstance(frequency_khz,bool): return None
    try: value=float(frequency_khz)
    except (TypeError,ValueError): return None
    if not math.isfinite(value): return None
    return next((band for low,high,band in BANDS_KHZ if low<=value<=high),None)


GRID_RE = re.compile(r'[A-R]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?\Z')


def sdr_grid(value, lat=None, lon=None):
    """Use validated director grid; fall back to trusted director GPS.

    The fallback produces a coarse 4-character Maidenhead locator. It never
    infers a callsign's QTH or guesses a country from broad regions.
    """
    if isinstance(value,str):
        clean=value.strip().upper()
        if GRID_RE.fullmatch(clean):
            return clean
    from .live_dx import valid_position
    coords=valid_position(lat,lon)
    if coords is None:return None
    latitude,longitude=coords
    # Clamp the extrema to the last grid cell rather than creating invalid
    # Maidenhead fields on the exact 90/180 degree boundaries.
    x=min(359.999999,max(0,longitude+180))
    y=min(179.999999,max(0,latitude+90))
    return (chr(65+int(x//20))+chr(65+int(y//10))+
            str(int((x%20)//2))+str(int(y%10)))


def read_status(path, now=None):
    """Return a bounded locally-reported status; no network queries."""
    now=time.time() if now is None else now
    try:
        location=Path(path)
        if location.stat().st_size>16384:return {}
        info=json.loads(location.read_text(encoding='utf-8'))
    except (ValueError,OSError,TypeError,UnicodeDecodeError):
        return {}
    if not isinstance(info,dict):return {}
    state=str(info.get('state') or '')
    data={'state':state,'band':band_of(info.get('frequency_khz'))}
    for key in ('receiver','receiver_id','visit','next_receiver','next_country','country'):
        value=info.get(key)
        if isinstance(value,str): data[key]=value[:100]
    # Coordinates come ONLY from the local director's trusted status JSON.
    # Never copy arbitrary RF packet content into this provenance object.
    from .live_dx import valid_position
    location=valid_position(info.get('lat'),info.get('lon'))
    if location is not None:
        data['lat'],data['lon']=location
    current_grid=sdr_grid(info.get('grid'),*(location if location else (None,None)))
    if current_grid is not None:data['grid']=current_grid
    next_grid=sdr_grid(info.get('next_grid'))
    if next_grid is not None:data['next_grid']=next_grid
    for key in ('jump_at','started_at'):
        try:
            value=float(info[key])
            if math.isfinite(value) and abs(value-now)<14*24*3600:
                data[key]=value
        except (TypeError,KeyError,ValueError):pass
    # The predicted next receiver can change. Display it as planned only.
    if state not in ('kiwi_requested','kiwi_connecting'):
        data.pop('jump_at',None)
        data.pop('next_receiver',None)
        data.pop('next_country',None)
        data.pop('next_grid',None)
    elif data.get('jump_at',0)<=now:
        data.pop('jump_at',None)
        data.pop('next_receiver',None)
        data.pop('next_country',None)
        data.pop('next_grid',None)
    return data


def receiver_context(path, now=None):
    """Attribution only for a requested/active Kiwi receiver with valid visit."""
    now=time.time() if now is None else now
    data=read_status(path,now)
    if (data.get('state')!='kiwi_requested' or not data.get('receiver_id')
            or not data.get('visit') or 'started_at' not in data
            or data.get('jump_at',0)<=now or data['started_at']>now+3):
        return {}
    return {'id':data['receiver_id'],'band':data.get('band'),
            **({'lat':data['lat'],'lon':data['lon']} if 'lat' in data and 'lon' in data else {})}


def next_switch(data, now=None):
    """Countdown to a *planned* SDR switch; never fabricate a schedule."""
    now=time.time() if now is None else now
    due=data.get('jump_at')
    if due is None or due<=now:return None
    remaining=max(0,math.ceil(due-now))
    return {'seconds':remaining,'label':f'{remaining//60:02d}:{remaining%60:02d}',
            'next':data.get('next_receiver') or 'Receiver selection',
            **({'country':data['next_country']} if data.get('next_country') else {}),
            **({'grid':data['next_grid']} if data.get('next_grid') else {}),
            'planned':True}
