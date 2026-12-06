"""Optional 16-bit offline challenge descriptor for Arcade Live 4-hex IDs.

Public codes are XXXX (minimal) or XXXX-YYYY (extended). XXXX is the *only*
on-air session ID; YYYY selects public question/options from stable, bundled
banks. Codes are not a secret or authorization credential: inspectable clients
can see the answer in a bundled trivia bank. Version bits 01 (0x4000..7FFF).
"""
from __future__ import annotations
from .live_trivia_bank import TRIVIA_PERMUTATIONS, TRIVIA_BANK_CAPACITY

VERSION = 0x4000
MASK = 0x3FFF
PERMUTATIONS = TRIVIA_PERMUTATIONS
BAND_BANK = ('40m','20m','2m','80m','10m','6m','70cm')


def make_descriptor(game, short_code, *, question_index=-1, choices=(), correct=-1, options=None):
    """Create an optional versioned descriptor or None if not representable."""
    from .live_games import QUESTIONS,GAMES
    if game == 'trivia':
        if not 0<=question_index<min(len(QUESTIONS),TRIVIA_BANK_CAPACITY):return None
        raw=QUESTIONS[question_index][1:]
        try:
            order=tuple(raw.index(choice) for choice in choices)
            rank=PERMUTATIONS.index(order)
        except (ValueError,IndexError):return None
        return VERSION | (question_index<<3) | rank
    if game == 'minority':
        return VERSION  # Built-in fixed prompt and choices, bank version 1.
    if game == 'geography':
        return VERSION | correct if 0<=correct<4 else None
    if game in ('dx_checkin','barricade','qrp'):
        return VERSION
    if game == 'game_vote':
        keys=list(GAMES)
        requested=options or []
        if requested != [key for key in keys if key in requested] or len(keys)>14:return None
        bits=sum(1<<keys.index(key) for key in requested)
        return VERSION | bits
    if game == 'band_vote':
        requested=list(options or [])
        if not 1<=len(requested)<=4 or any(b not in BAND_BANK for b in requested):return None
        bits=0
        for i,band in enumerate(requested):bits|=(1+BAND_BANK.index(band)) << (3*i)
        return VERSION | bits
    return None


def reconstruct(code):
    """Public text/choices from an eight-hex code. No remote lookup required.

    Does not return correct trivia answers. The *bank itself* remains readable
    on disk by a motivated player, so this is for fun, not secret exams.
    """
    from .live_round_codes import split_code, GAME_CODES
    from .live_games import QUESTIONS,GAMES
    from .live_geography import clue_for,map_points
    short,descriptor=split_code(code)
    if descriptor is None:return None
    game=next((name for name,(kind,_) in GAME_CODES.items() if kind==int(short[0],16)),None)
    payload=descriptor&MASK
    if game=='trivia':
        question_id=payload>>3
        rank=payload&7
        if question_id>=len(QUESTIONS):
            raise ValueError('Invalid or incompatible NCVEC trivia bank descriptor')
        q=QUESTIONS[question_id];order=PERMUTATIONS[rank]
        from .live_trivia_bank import trivia_identifier
        return dict(game=game,prompt=q[0],choices=[q[1+i] for i in order],
                    question_id=question_id,question_pool_id=trivia_identifier(question_id))
    if game=='minority':
        if payload:raise ValueError('Unknown Minority Rules variant')
        return dict(game=game,prompt='Choose the least popular option!',
                    choices=['Diamond','Moon','Star','Lightning'])
    if game=='geography':
        if payload>3:raise ValueError('Unknown Geography variant')
        return dict(game=game,prompt=clue_for(short,payload),choices=[f'Map location {c}' for c in 'ABCD'],
                    geo=dict(markers=map_points(short)))
    if game=='qrp':
        if payload:raise ValueError('Unknown QRP variant')
        return dict(game=game,prompt='Lowest successfully decoded SNR wins.',choices=['Check in'])
    if game=='barricade':
        if payload:raise ValueError('Unknown Barricade variant')
        from .live_progression import ACTIONS,BARRICADE_PROMPT
        return dict(game=game,prompt=BARRICADE_PROMPT,choices=list(ACTIONS))
    if game=='dx_checkin':
        if payload:raise ValueError('Unknown DX challenge variant')
        return dict(game=game,prompt='Share your 4-character grid. Furthest reception wins.',choices=[])
    if game=='game_vote':
        keys=list(GAMES)
        if payload==0 or payload & ~((1<<len(keys))-1):raise ValueError('Unknown game vote options')
        return dict(game=game,prompt='Vote for the next minigame',
                    choices=[GAMES[key][0] for i,key in enumerate(keys) if payload & (1<<i)])
    if game=='band_vote':
        choices=[]
        seen_zero=False
        for i in range(4):
            digit=(payload>>(3*i))&7
            if digit==0:seen_zero=True
            elif seen_zero or digit>len(BAND_BANK):raise ValueError('Invalid band selection descriptor')
            else:choices.append(BAND_BANK[digit-1])
        if not choices or len(set(choices))!=len(choices):raise ValueError('Invalid band selection descriptor')
        return dict(game=game,prompt='Vote for the next band',choices=choices)
    return None


def format_extended(short,descriptor):
    return f'{short}-{descriptor:04X}' if descriptor is not None else None
