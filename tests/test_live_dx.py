"""Opt-in DX check-in scoring, authenticated receiver coordinates and persistence."""
import json
import math
import pytest
from radio_arcade.live_dx import (normalize_grid,encode_grid,decode_grid,grid_center,
    distance_km,dx_points,checkin_packet,valid_position)
from radio_arcade.live_games import LiveGames,submission
from radio_arcade.live_round_codes import code_hint
from radio_arcade.live_cues import public_cue
from radio_arcade.live_receivers import read_status,receiver_context
from radio_arcade.wire import decode,encode,Kind

class Clock:
    def __init__(self):self.now=1000
    def __call__(self):return self.now
    def advance(self,seconds):self.now+=seconds


def test_maidenhead_grid_packing_2_bytes_all_boundaries():
    for grid in ('AA00','CN85','FN31','RR99','EM10','QL00'.replace('Q','P')):
        binary=encode_grid(grid)
        assert len(binary)==2
        assert decode_grid(binary)==grid
        assert normalize_grid(grid.lower())==grid
    assert encode_grid('CN85')!=encode_grid('CN86')
    for bad in ('', 'CN8','ZZ99','CN8599','CN8A','1234','JN8X','AA-1','SA99','   '):
        with pytest.raises(ValueError):encode_grid(bad)
    for bad in (b'',b'\x00',b'\xff\xff',b'\x00\x00\x00'):
        with pytest.raises(ValueError):decode_grid(bad)
    assert grid_center('CN85')==(45.5,-123)
    assert distance_km('CN85',45.5,-123)==0
    assert 7500<distance_km('CN85',52,13)<10000
    assert [dx_points(km) for km in (0,100,500,1000,2000,3000,5000,8000,10100)]==[25,25,50,71,100,122,158,200,200]
    assert dx_points(25000)==200
    assert valid_position(float('nan'),0) is None
    assert valid_position(True,0) is None
    assert valid_position(91,0) is None


def test_two_byte_dx_payload_and_old_one_byte_answer_untouched():
    dx=checkin_packet('AG7SU','6ABC','CN85')
    trivia=submission('AG7SU','1ABC','A')
    assert dx.kind==trivia.kind==Kind.LIVE_SUBMISSION
    assert len(dx.payload)==2 and len(trivia.payload)==1
    assert len(encode(dx))==len(encode(trivia))+1
    assert decode(encode(dx))==dx
    assert code_hint('6ABC')['game_key']=='dx_checkin'
    with pytest.raises(ValueError):checkin_packet('AG7SU','1ABC','CN85')


def test_host_uses_best_verified_rx_distance_not_player_claims(tmp_path):
    clock=Clock();path=tmp_path/'dx.db'
    host=LiveGames(path,clock)
    host.start(30,game='dx_checkin',mode='fixed')
    code=host.snapshot()['round']['code']
    ag=checkin_packet('AG7SU',code,'CN85')
    other=checkin_packet('K7ABC',code,'FN31')
    assert host.receive(ag)  # Heard without a located SDR, no distance score.
    assert host.snapshot()['round']['dx']['located']==0
    assert host.receive(ag,receiver='local',band='40m',receiver_lat=45,receiver_lon=-123)
    short=host.snapshot()['round']['dx']['leaders'][0]['km']
    assert short<100
    assert host.receive(ag,receiver='berlin',band='20m',receiver_lat=52.5,receiver_lon=13.4)
    assert host.receive(other,receiver='berlin',band='20m',receiver_lat=52.5,receiver_lon=13.4)
    snap=host.snapshot()
    assert snap['round']['dx']['checked_in']==2
    assert snap['round']['dx']['located']==2
    best=snap['round']['dx']['leaders'][0]
    assert best['callsign']=='AG7SU' and best['receiver']=='berlin'
    assert best['points']==dx_points(best['km'])
    assert best['km']>short
    assert not host.receive(ag,receiver='berlin',band='20m',receiver_lat=52.5,receiver_lon=13.4)
    assert not host.receive(checkin_packet('AG7SU',code,'FN31'),receiver='tokyo',receiver_lat=35,receiver_lon=139)
    assert not host.receive(ag,receiver='fabricated',receiver_lat=900,receiver_lon=0)
    assert len(host.snapshot()['round']['dx']['leaders'])==2
    achievements=[x['title'] for x in host.snapshot()['achievements']]
    assert 'Personal DX record' in achievements
    assert 'SDR #2 this round' in achievements
    assert 'New band' in achievements
    assert snap['game']==[]
    cue=public_cue(snap)
    assert cue['dx']['leaders'][0]['callsign']=='AG7SU'
    assert cue['dx']['self_reported'] is True
    assert 'winning_choices' not in cue
    host.close()
    host=LiveGames(path,clock)
    assert host.snapshot()['round']['dx']['leaders'][0]['receiver']=='berlin'
    assert host.reveal()
    result=host.snapshot()
    assert result['game'][0]=={'callsign':'AG7SU','points':best['points']}
    assert result['round']['dx']['leaders'][0]['km']==best['km']
    assert 'winning_choices' not in public_cue(result)
    assert not host.receive(ag,receiver='other',receiver_lat=0,receiver_lon=0)
    host.close()


def test_no_coords_or_untrusted_packet_cannot_score(tmp_path):
    clock=Clock();host=LiveGames(tmp_path/'dx.db',clock)
    host.start(1,game='dx_checkin')
    code=host.snapshot()['round']['code']
    good=checkin_packet('K7ABC',code,'CN85')
    assert host.receive(good,receiver='unknown',band='40m')
    assert host.snapshot()['round']['dx']['leaders']==[]
    assert not host.receive(submission('K7ABC',code,'A'),receiver='faked',receiver_lat=0,receiver_lon=0)
    corrupt=type(good)(good.game,good.kind,good.session,0,0,good.source,good.destination,b'\xff\xff')
    assert not host.receive(corrupt,receiver='receiver',receiver_lat=0,receiver_lon=0)
    clock.advance(61)
    assert not host.receive(good,receiver='later',receiver_lat=45,receiver_lon=-123)
    assert host.tick()
    assert host.snapshot()['game']==[]
    host.close()


def test_receiver_coordinates_only_from_valid_local_status(tmp_path):
    now=1500;path=tmp_path/'status.json'
    base=dict(state='kiwi_requested',receiver_id='kiwi-1',visit='visit-1',
              started_at=now-5,jump_at=now+100,frequency_khz=14074,
              receiver='Berlin SDR',lat=52.52,lon=13.405)
    path.write_text(json.dumps(base))
    assert receiver_context(path,now)==dict(id='kiwi-1',band='20m',lat=52.52,lon=13.405)
    assert read_status(path,now)['receiver']=='Berlin SDR'
    base['lat']=float('nan');path.write_text(json.dumps(base))
    assert 'lat' not in receiver_context(path,now)
    base['lat']=52.52;base['jump_at']=now-2;path.write_text(json.dumps(base))
    assert receiver_context(path,now)=={}
    base['jump_at']=now+100;base['state']='kiwi_connecting';path.write_text(json.dumps(base))
    assert receiver_context(path,now)=={}


def test_party_votes_select_dx_then_still_next_band(tmp_path,monkeypatch):
    monkeypatch.setattr("radio_arcade.live_games.random.sample",lambda games,n:games[:n])
    clock=Clock();host=LiveGames(tmp_path/'party.db',clock)
    host.start(1,mode='party',vote_minutes=1,reveal_seconds=1,bands=['20m','40m'])
    host.reveal();clock.advance(1);host.tick()
    vote=host.snapshot()['round']
    assert len(vote['choices'])==4
    assert vote['choices'][3]=='DX Challenge · Longest Check-In'
    assert host.receive(submission('AG7SU',vote['code'],'D'))
    clock.advance(60);host.tick();clock.advance(1);host.tick()
    band=host.snapshot()['round'];assert band['game_key']=='band_vote'
    assert host.receive(submission('AG7SU',band['code'],'B'))
    clock.advance(60);host.tick();clock.advance(1);host.tick()
    now=host.snapshot()
    assert now['round']['game_key']=='dx_checkin'
    assert now['round']['code'][0]=='6' and now['band']=='40m'
    host.close()


def test_actual_service_ingress_uses_only_local_director_coordinates(tmp_path,monkeypatch):
    import time
    from radio_arcade.service import ArcadeService
    from radio_arcade.wire import encode
    host=LiveGames(tmp_path/'dx.db')
    host.start(10,game='dx_checkin')
    code=host.snapshot()['round']['code']
    path=tmp_path/'director-status.json'
    now=time.time()
    def publish(receiver,lat,lon,state='kiwi_requested'):
        path.write_text(json.dumps(dict(state=state,receiver_id=receiver,visit='id-001',
            receiver=receiver,frequency_khz=14074,jump_at=now+120,
            started_at=now-2,lat=lat,lon=lon)))
    svc=object.__new__(ArcadeService)
    svc.callsign='AG7SU';svc.live_games=host;svc._emit=lambda *args,**kwargs:None
    monkeypatch.setenv('RADIO_ARCADE_RECEIVER_STATUS_FILE',str(path))
    raw=encode(checkin_packet('K7ABC',code,'CN85'))
    publish('local',45.5,-123)
    svc.receive_frame(raw)
    assert host.snapshot()['round']['dx']['leaders'][0]['km']==0
    publish('europe',52.52,13.405)
    svc.receive_frame(raw)
    leaders=host.snapshot()['round']['dx']['leaders']
    assert len(leaders)==1 and leaders[0]['receiver']=='europe'
    assert leaders[0]['km']>8000
    publish('connecting',-33,151,'kiwi_connecting')
    svc.receive_frame(raw)
    assert len(host.snapshot()['round']['dx']['leaders'])==1
    assert host.snapshot()['round']['dx']['leaders'][0]['receiver']=='europe'
    host.close()


def test_tx_service_only_transmits_after_explicit_checkin_action(tmp_path):
    from radio_arcade.service import ArcadeService
    host=LiveGames(tmp_path/'dx.db')
    svc=object.__new__(ArcadeService)
    svc.callsign='AG7SU';svc.live_games=host
    svc.tx_enabled=True;svc.observer_mode=False
    frames=[];svc._transmit=frames.append
    svc.submit_live_checkin('6ABC','cn85')
    assert len(frames)==1
    packet=decode(frames[0]);assert packet.kind==Kind.LIVE_SUBMISSION
    assert decode_grid(packet.payload)=='CN85'
    svc.tx_enabled=False
    with pytest.raises(ValueError,match='Enable TX'):
        svc.submit_live_checkin('6ABC','CN85')
    svc.tx_enabled=True
    host.start(1,game='dx_checkin')
    with pytest.raises(ValueError,match='host'):
        svc.submit_live_checkin('6ABC','CN85')
    assert len(frames)==1
    host.close()
