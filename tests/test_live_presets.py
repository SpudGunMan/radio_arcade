"""Preset clocks, SDR handoffs, ballots, persistence and backwards compatibility."""
import sqlite3
import pytest
from radio_arcade.live_games import LiveGames,submission
from radio_arcade.live_presets import PRESETS,DEFAULT_PRESET,LEGACY_TIMING,resolve_timing
from radio_arcade.live_broadcast import presentation_model


class Clock:
    def __init__(self):self.now=1000.
    def __call__(self):return self.now
    def advance(self,seconds):self.now+=seconds


@pytest.mark.parametrize('key,answer,vote,reveal',[
    ('local',3,1,15),('regional',30,8,60),('global',1440,20,90),
])
def test_preset_persists_times_and_uses_exact_answer_deadline(tmp_path,key,answer,vote,reveal):
    clock=Clock();path=tmp_path/(key+'.db');host=LiveGames(path,clock)
    host.start(preset=key,mode='party',bands=['20m','40m'],game='geography')
    snap=host.snapshot();original=snap['round']['code']
    assert snap['timing']==dict(preset=key,round_minutes=answer,
                                 vote_minutes=vote,reveal_seconds=reveal)
    assert snap['ends_at'] is None
    assert snap['round']['deadline']-clock.now==answer*60
    assert snap['phase']=='accepting'
    assert host.receive(submission('K7ABC',original,'A'),receiver='sdr-one',band='20m')
    # A second SDR during the same answer window can see the answer too.
    clock.advance(answer*60-1)
    assert host.receive(submission('K7ABC',original,'A'),receiver='sdr-two',band='20m')
    assert not host.receive(submission('K7ABC',original,'B'))
    assert len(host.snapshot()['round']['entries'])==1
    assert any(a['title']=='SDR #2 this round' for a in host.snapshot()['achievements'])
    assert len(host.snapshot()['game'])==0
    host.close()
    host=LiveGames(path,clock)
    assert host.snapshot()['timing']['preset']==key
    clock.advance(1)
    assert host.tick()
    assert host.snapshot()['round']['revealed']
    assert not host.receive(submission('K7ABC',original,'A'))
    clock.advance(reveal)
    assert host.tick()
    game_vote=host.snapshot()['round']
    assert game_vote['game_key']=='game_vote'
    assert game_vote['deadline']-clock.now==vote*60
    assert host.receive(submission('K7ABC',game_vote['code'],'C'))
    clock.advance(vote*60)
    assert host.tick()
    assert host.snapshot()['round']['revealed']
    clock.advance(reveal)
    assert host.tick()
    band_vote=host.snapshot()['round']
    assert band_vote['game_key']=='band_vote'
    assert band_vote['deadline']-clock.now==vote*60
    assert not host.receive(submission('K7ABC',original,'A'))
    host.close()


def test_global_is_24_hour_game_not_24_hour_event(tmp_path):
    clock=Clock();host=LiveGames(tmp_path/'global.db',clock)
    host.start(preset='global',mode='fixed',game='minority')
    first=host.snapshot()['round']['code']
    clock.advance(24*60*60)
    # At the exact deadline, the public round is closed by tick; no unvalidated
    # extra answers are admitted after it.
    assert host.tick()
    assert host.snapshot()['active']
    clock.advance(90);assert host.tick()
    assert host.snapshot()['active']
    assert host.snapshot()['round']['code']!=first
    assert host.snapshot()['round']['deadline']-clock.now==86400
    assert host.snapshot()['ends_at'] is None
    host.close()


def test_optional_event_cap_distinct_from_round_duration(tmp_path):
    clock=Clock();host=LiveGames(tmp_path/'event.db',clock)
    host.start(preset='global',duration_minutes=180,mode='fixed')
    snap=host.snapshot()
    assert snap['ends_at']-clock.now==3*3600
    assert snap['round']['deadline']-clock.now==3*3600
    clock.advance(180*60)
    assert host.tick()
    assert not host.snapshot()['active']
    host.close()


def test_edits_override_selected_preset_without_altering_definitions(tmp_path):
    clock=Clock();host=LiveGames(tmp_path/'custom.db',clock)
    host.start(preset='regional',minutes=55,vote_minutes=12,reveal_seconds=20,
               mode='party')
    snap=host.snapshot()
    assert snap['timing']==dict(preset='regional',round_minutes=55,
                                 vote_minutes=12,reveal_seconds=20)
    assert snap['round']['deadline']-clock.now==3300
    assert PRESETS['regional'].round_minutes==30
    host.close()
    with pytest.raises(ValueError,match='Unknown'):
        resolve_timing('space')
    with pytest.raises(ValueError,match='integer'):
        resolve_timing('local',vote_minutes='5')
    with pytest.raises(ValueError,match='Invalid'):
        another=LiveGames(':memory:')
        try:another.start(preset='local',minutes=1441)
        finally:another.close()


def test_legacy_programmatic_defaults_unchanged(tmp_path):
    host=LiveGames(tmp_path/'legacy.db',Clock())
    host.start()
    assert host.snapshot()['timing']==dict(preset='custom',**LEGACY_TIMING)
    host.close()


def test_broadcast_model_describes_selected_pacing(tmp_path):
    clock=Clock();host=LiveGames(tmp_path/'banner.db',clock)
    host.start(preset='global')
    model=presentation_model(host.snapshot(),{},now=clock())
    assert model['pace']=='global'
    assert model['timer']=='24:00:00'
    host.close()
