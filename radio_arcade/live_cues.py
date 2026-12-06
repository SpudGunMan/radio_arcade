"""Versioned, public, transport-neutral cue for Arcade Live followers.

This is *not* an RF message or network server. A future opted-in HTTP/SSE
companion, a stream overlay, or an authorized net controller can distribute
the same public fields without requiring the receive-only game host to TX.
"""
from __future__ import annotations
from .live_round_codes import code_hint

SCHEMA = 'radio-arcade.live-cue.v1'
CLIENT_TAB = 'arcade:live'
# Separate game logic from client UI routing. All current A-D rounds share
# the generic Live Games entrypoint; future map/drawing games may differ.
TAB_ROUTES = {'trivia':CLIENT_TAB, 'minority':CLIENT_TAB,
              'game_vote':CLIENT_TAB, 'band_vote':CLIENT_TAB, 'geography':CLIENT_TAB, 'dx_checkin':CLIENT_TAB}


def public_cue(snapshot):
    """Only public round metadata. Keep hidden answers and private votes out."""
    round_data = snapshot.get('round') or {}
    active=bool(snapshot.get('active'))
    if not active or not round_data:
        return {'schema':SCHEMA,'active':False,'client_tab':CLIENT_TAB}
    options=[str(x)[:250] for x in round_data.get('choices',[])[:4]]
    game_key=str(round_data.get('game_key') or '')[:32]
    # A typed code can select the local interface without the cue feed.
    hint=code_hint(round_data.get('code'))
    client_tab=TAB_ROUTES.get(game_key,CLIENT_TAB)
    voting=bool(round_data.get('voting'))
    revealed=bool(round_data.get('revealed'))
    cue={'schema':SCHEMA, 'active':True,'client_tab':client_tab,
         'activity':'vote' if voting else 'answer',
         'game':game_key,
         'code_game_hint':hint['game_key'] if hint else None,
         'title':str(round_data.get('title') or '')[:100],
         'prompt':str(round_data.get('question') or '')[:300],
         'round_code':str(round_data.get('code') or ''),
         'extended_code':round_data.get('extended_code'),
         'deadline':snapshot.get('transition_at') or round_data.get('deadline'),
         'phase':snapshot.get('phase'),
         'band':snapshot.get('band'),
         'options':options, 'choice_keys':'ABCD'[:len(options)],
         'state':'revealed' if revealed else 'open',
         'instruction':'Enter the 4-hex code or optional 8-hex extended code in Arcade Live',
         'client_action':'open_tab'}
    if round_data.get('dx'):
        cue['dx'] = round_data['dx']
    if round_data.get('qrp'):
        cue['qrp']=round_data['qrp']
    if round_data.get('battle'):
        cue['battle']=round_data['battle']
    if round_data.get('geo'):
        cue['geography'] = round_data['geo']
    if revealed and 'winners' in round_data and game_key not in ('dx_checkin','barricade','qrp'):
        cue['winning_choices']=[int(i) for i in round_data['winners']]
    return cue
