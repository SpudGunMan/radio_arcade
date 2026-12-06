"""Typed 4-hex game codes, backwards compatibility and RF cost budget."""
import sqlite3
import pytest
from radio_arcade.live_round_codes import GAME_CODES, code_hint, new_typed_code
from radio_arcade.live_games import LiveGames,submission
from radio_arcade.wire import Kind,encode,decode

class Clock:
    def __init__(self):self.now=1000
    def __call__(self):return self.now
    def advance(self,n):self.now+=n

def test_code_nibble_selects_game_without_new_wire_bytes():
    assert len({v[0] for v in GAME_CODES.values()})==len(GAME_CODES)
    for key,(type_id,title) in GAME_CODES.items():
        code=f'{new_typed_code(key):04X}'
        assert len(code)==4 and code[0]==f'{type_id:X}'
        assert code_hint(code.lower())==dict(game_key=key,title=title,code=code,
            extended_code=None,
            activity='vote' if key.endswith('_vote') else 'answer',tab='arcade:live')
        wire=encode(submission('K7ABC',code,'D'))
        decoded=decode(wire)
        assert decoded.kind==Kind.LIVE_SUBMISSION
        assert decoded.session==int(code,16)
        assert decoded.payload==b'\x03'
        assert len(wire)==len(encode(submission('K7ABC',code+'-4000','D')))
        assert wire==encode(submission('K7ABC',code+'-4000','D'))
    # New eight-digit codes carry the same short on-air session ID.
    assert decode(encode(submission('K7ABC','1ABC4000','A'))).session==0x1ABC
    assert code_hint('1ABC4000')['game_key']=='trivia'
    assert code_hint('FFFFFFFF') is None
    assert code_hint('E1') is None
    assert code_hint('E1Q0') is None
    with pytest.raises(ValueError):submission('K7ABC','FFF','A')


def test_late_vote_then_decided_game_and_band(tmp_path,monkeypatch):
    monkeypatch.setattr("radio_arcade.live_games.random.sample",lambda games,n:games[:n])
    clock=Clock();host=LiveGames(tmp_path/'arcade.db',clock)
    host.start(1,mode='party',game='minority',bands=['20m','40m'],
               vote_minutes=1,reveal_seconds=1)
    first=host.snapshot()['round']['code']
    assert first[0]=='2'
    assert host.reveal()
    clock.advance(1); assert host.tick()
    vote=host.snapshot()['round']['code']
    assert vote[0]=='3' and vote!=first
    assert host.receive(submission('K7ABC',vote,'A'))
    clock.advance(60);assert host.tick()
    clock.advance(1);assert host.tick()
    band_vote=host.snapshot()['round']['code']
    assert band_vote[0]=='4'
    assert host.receive(submission('K7ABC',band_vote,'B'))
    clock.advance(60);assert host.tick()
    assert host.snapshot()['band']=='40m'
    clock.advance(1);assert host.tick()
    next_game=host.snapshot()['round']['code']
    assert next_game[0]=='1' and next_game not in (first,vote,band_vote)
    assert not host.receive(submission('K7ABC',vote,'A'))
    assert host.receive(submission('K7ABC',next_game,'D'))
    host.close()


def test_persistent_non_reuse_even_on_restart_and_collision(tmp_path,monkeypatch):
    from radio_arcade import live_games
    clock=Clock();path=tmp_path/'live.db'
    host=LiveGames(path,clock)
    monkeypatch.setattr(live_games,'new_typed_code',lambda key:0x1000)
    host.start(1)
    assert host.snapshot()['round']['code']=='1000'
    assert host.reveal()
    clock.advance(90)
    assert host.tick()
    assert host.snapshot()['round']['code']=='1001'
    host.close()
    host=LiveGames(path,clock)
    assert host.snapshot()['round']['code']=='1001'
    host.reveal()
    clock.advance(90)
    host.tick()
    assert host.snapshot()['round']['code']=='1002'
    host.close()


def test_full_namespace_fails_closed_without_reusing_stale_code(tmp_path,monkeypatch):
    from radio_arcade import live_games
    monkeypatch.setattr(live_games,'new_typed_code',lambda key:0x1000)
    host=LiveGames(tmp_path/'live.db',Clock())
    with host.db:
        host.db.executemany('INSERT INTO live_rounds(code,event,question,choices,correct,deadline,revealed) VALUES(?, ?, 0, "[]", 0, 0, 0)',
            [(n,'old') for n in range(0x1000,0x2000)])
    with pytest.raises(ValueError,match='No unused four-character codes'):
        host.start(1)
    # A transaction failure cannot leave an active session with no round.
    assert not host.snapshot()['active']
    host.close()
