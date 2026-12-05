"""Tiny voluntary 4-character Maidenhead check-ins for Arcade Live DX rounds.

A 4-character grid has 18*18*10*10 = 32,400 positions and fits into an
unsigned 16-bit packet payload. No separate registration, ACK or Ragtime/Data2G
framing change is necessary. Grid is self-reported, not location proof.
"""
from __future__ import annotations
import math
import re

GRID_RE = re.compile(r'[A-R]{2}[0-9]{2}\Z')
MAX_GRID_INDEX = 18 * 18 * 10 * 10


def normalize_grid(value):
    if not isinstance(value,str):raise ValueError('Enter a 4-character Maidenhead grid, e.g. CN85')
    value=value.strip().upper()
    if not GRID_RE.fullmatch(value):
        raise ValueError('Enter a 4-character Maidenhead grid, e.g. CN85')
    return value


def encode_grid(value):
    value=normalize_grid(value)
    index=(((ord(value[0])-65)*18+(ord(value[1])-65))*10+int(value[2]))*10+int(value[3])
    return index.to_bytes(2,'big')


def decode_grid(payload):
    if len(payload)!=2:raise ValueError('DX check-in must contain a packed 4-character grid')
    n=int.from_bytes(payload,'big')
    if n>=MAX_GRID_INDEX:raise ValueError('DX check-in grid index out of range')
    second_digit=n%10;n//=10
    first_digit=n%10;n//=10
    second_letter=n%18;n//=18
    return chr(n+65)+chr(second_letter+65)+str(first_digit)+str(second_digit)


def grid_center(grid):
    grid=normalize_grid(grid)
    return ((ord(grid[1])-65)*10-90+int(grid[3])+.5,
            (ord(grid[0])-65)*20-180+int(grid[2])*2+1)


def valid_position(lat,lon):
    if isinstance(lat,bool) or isinstance(lon,bool):return None
    try:
        lat=float(lat);lon=float(lon)
    except (TypeError,ValueError):return None
    return (lat,lon) if math.isfinite(lat) and math.isfinite(lon) and -90<=lat<=90 and -180<=lon<=180 else None


def distance_km(grid,lat,lon):
    point=valid_position(lat,lon)
    if point is None:raise ValueError('Trusted receiver coordinates required for DX scoring')
    glat,glon=grid_center(grid)
    rlat,rlon=point
    a,b=math.radians(glat),math.radians(rlat)
    dlon=math.radians(rlon-glon)
    hav=math.sin((b-a)/2)**2+math.cos(a)*math.cos(b)*math.sin(dlon/2)**2
    return round(12742*math.asin(math.sqrt(min(1,max(0,hav)))),1)


def dx_points(km):
    """One best located reception per round; 25–200 points, 100 at 2,000 km."""
    return min(200,max(25,round(100*math.sqrt(max(0,float(km))/2000))))


def checkin_packet(callsign,code,grid):
    from .live_games import TRIVIA
    from .wire import Packet,Kind
    from .live_round_codes import split_code
    short,_descriptor=split_code(code)
    if short[0]!='6':raise ValueError('Enter a 6xxx DX Challenge game code')
    return Packet(TRIVIA,Kind.LIVE_SUBMISSION,int(short,16),0,0,callsign,'*',encode_grid(grid))
