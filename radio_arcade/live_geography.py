"""Four-location Arcade Live Globus rounds using the existing offline atlas.

The 4-hex code determines WHICH four *unlabeled* geographic markers are
shown. The host separately draws the winning marker using a private random
choice; it announces only the corresponding country/prefix clue. Thus the
code alone cannot reveal which of the four is correct. No coordinates or
answers need to be sent over RF: A-D is the existing one-byte reply.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from random import Random

from .geo_challenge import question_pool, distance_km

GAME_KEY = 'geography'
TYPE_ID = 5
# Bit 11 of the 12-bit nonce chooses the difficulty, remaining 11 seed the
# four geography locations. This is stable once a game code is published.
MODES = ('country', 'prefix')
PALETTE = ('#46E7B6', '#55B9FF', '#FFCB67', '#FF81AD')


@dataclass(frozen=True)
class Marker:
    lat: float
    lon: float
    answer: str  # Local reference only; never expose before reveal.
    clue: str


def mode_for_code(code: str) -> str:
    code = str(code).strip().upper()
    if len(code) != 4 or code[0] != '5' or not all(c in '0123456789ABCDEF' for c in code):
        raise ValueError('Globus Live requires a 5xxx game code')
    return MODES[(int(code, 16) >> 11) & 1]


@lru_cache(maxsize=4096)
def markers_for_code(code: str) -> tuple[Marker, ...]:
    code = str(code).strip().upper()
    mode = mode_for_code(code)
    pool = question_pool(mode)
    rng = Random((int(code,16) & 0x0FFF) ^ 0x57472A91)
    indices = list(range(len(pool)))
    rng.shuffle(indices)
    selected = []
    # Widely separated markers give players four recognizably different map
    # locations and keep the click targets apart in Ragtime's Globus UI.
    for idx in indices:
        row = pool[idx]
        if all(distance_km(row.lat,row.lon,point.lat,point.lon) >= 2500 for point in selected):
            selected.append(row)
        if len(selected) == 4:
            break
    if len(selected) != 4:
        raise ValueError('Geography atlas lacks four well separated locations')
    return tuple(Marker(round(p.lat,4),round(p.lon,4),p.answer,p.text) for p in selected)


def map_points(code: str) -> list[dict]:
    """Safe public candidate coordinates: no correct index or country label."""
    return [dict(lat=m.lat,lon=m.lon,letter=chr(65+i)) for i,m in enumerate(markers_for_code(code))]


def clue_for(code: str, answer_index: int) -> str:
    marks=markers_for_code(code)
    if not 0 <= answer_index < len(marks):
        raise ValueError('Geography answer index must be A-D')
    if mode_for_code(code) == 'prefix':
        return 'Find callsign prefix: ' + marks[answer_index].clue
    return 'Locate the country: ' + marks[answer_index].clue


def marker_near(lat, lon, code, *, max_distance_km=1100):
    """Resolve a Globus click to the nearest displayed A-D marker.

    Require proximity instead of silently turning a click anywhere into a
    guess. A click on the wrong part of the globe is never an implicit TX.
    """
    try:
        lat=float(lat);lon=float(lon)
        if not (-90<=lat<=90 and -180<=lon<=180):return None
    except (ValueError,TypeError):return None
    distances=[distance_km(lat,lon,p.lat,p.lon) for p in markers_for_code(code)]
    nearest=min(range(len(distances)),key=distances.__getitem__)
    return chr(65+nearest) if distances[nearest]<=max_distance_km else None
