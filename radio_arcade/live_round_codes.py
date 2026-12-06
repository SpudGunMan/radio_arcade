"""Arcade Live short or optional extended codes sharing a 16-bit RF ID.

Short: [type nibble][12-bit non-reused round nonce]. Extended: short plus
versioned 16-bit public challenge descriptor, hyphen optional when entering.
Only the short 16-bit ID goes over the air; extension never affects RF bytes.
"""
from __future__ import annotations
import re
import secrets

GAME_CODES = {
    'trivia': (1, 'Amateur Radio Trivia'),
    'minority': (2, 'Minority Rules'),
    'game_vote': (3, 'Vote: Next Game'),
    'band_vote': (4, 'Vote: Next Band'),
    'geography': (5, 'Globus Geography'),
    'dx_checkin': (6, 'DX Challenge · Longest Check-In'),
    'barricade': (7, 'Barricade · Cyan vs Amber'),
    'qrp': (8, 'QRP Challenge · Whisper Wins'),
}
BY_TYPE = {item[0]: (key,item[1]) for key,item in GAME_CODES.items()}
NONCE_SIZE = 1 << 12
_NONCE_MASK = NONCE_SIZE - 1
_CODE_RE = re.compile(r'(?:[0-9A-F]{4}|[0-9A-F]{8}|[0-9A-F]{4}-[0-9A-F]{4})\Z')


def split_code(value):
    if not isinstance(value,str):raise ValueError('Enter a 4-hex code or an 8-hex extended code')
    code=value.strip().upper()
    if not _CODE_RE.fullmatch(code):
        raise ValueError('Enter a 4-hex code or an 8-hex extended code')
    raw=code.replace('-','')
    short=raw[:4]
    if int(short,16)==0 or int(short[0],16) not in BY_TYPE:
        raise ValueError('Unrecognized Arcade Live game type')
    descriptor=int(raw[4:],16) if len(raw)==8 else None
    if descriptor is not None and descriptor>>14 != 1:
        raise ValueError('Unsupported extended game code version')
    return short,descriptor


def new_typed_code(game_key):
    if game_key not in GAME_CODES:
        raise ValueError('Unassigned Arcade Live game type: '+str(game_key))
    return (GAME_CODES[game_key][0]<<12) | secrets.randbits(12)


def next_candidate(code):
    return (code&0xF000)|((code+1)&_NONCE_MASK)


def code_hint(code):
    try:short,descriptor=split_code(code)
    except ValueError:return None
    key,title=BY_TYPE[int(short[0],16)]
    return dict(game_key=key,title=title,code=short,
                extended_code=(short+'-'+f'{descriptor:04X}' if descriptor is not None else None),
                activity='vote' if key.endswith('_vote') else 'answer',tab='arcade:live')
