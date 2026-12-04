"""Four-character typed Arcade Live game codes, sent in the existing u64 ID.

Format: [type nibble][12-bit identifier]. Game type determines client UI;
the lower bits distinguish rounds, including new rounds after a vote. These
are *routing hints*, not authorization, band information or active-round proof.
Older eight-character hexadecimal codes remain valid for RF submissions.
"""
from __future__ import annotations
import re
import secrets

# Stable client-navigation IDs: reserve 0 for legacy, 1..4 allocated.
# Extending past 15 activity types requires a versioned/longer-code escape.
GAME_CODES = {
    'trivia': (1, 'Amateur Radio Trivia'),
    'minority': (2, 'Minority Rules'),
    'game_vote': (3, 'Vote: Next Game'),
    'band_vote': (4, 'Vote: Next Band'),
    'geography': (5, 'Globus Geography'),
    'dx_checkin': (6, 'DX Challenge · Longest Check-In'),
    'dx_checkin': (6, 'DX Challenge · Longest Check-In'),
}
BY_TYPE = {item[0]: (key,item[1]) for key,item in GAME_CODES.items()}
NONCE_SIZE = 1 << 12
_NONCE_MASK = NONCE_SIZE - 1
_CODE_RE = re.compile(r'(?:[0-9A-F]{4}|[0-9A-F]{8})\Z')


def new_typed_code(game_key):
    """Provide a randomized starting code; host searches for unused values."""
    if game_key not in GAME_CODES:
        raise ValueError('Unassigned Arcade Live game type: ' + str(game_key))
    return (GAME_CODES[game_key][0] << 12) | secrets.randbits(12)


def next_candidate(code):
    """Cycle inside a game type without affecting the activity nibble."""
    return (code & 0xF000) | ((code + 1) & _NONCE_MASK)


def code_hint(code):
    """Offline client routing. Old eight-digit codes remain sendable as-is."""
    if not isinstance(code,str):return None
    code=code.strip().upper()
    if not _CODE_RE.fullmatch(code) or len(code)!=4:return None
    record=BY_TYPE.get(int(code[0],16))
    if not record:return None
    key,title=record
    return {'game_key':key,'title':title,'code':code,
            'activity':'vote' if key.endswith('_vote') else 'answer',
            'tab':'arcade:live'}
