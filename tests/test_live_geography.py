"""Geography host, deterministic map and complete over-the-air A-D flows."""
import json
from radio_arcade.live_geography import (
    markers_for_code, map_points, mode_for_code, marker_near, clue_for,
)
from radio_arcade.live_games import GAMES, LiveGames, submission
from radio_arcade.live_cues import public_cue
from radio_arcade.live_round_codes import code_hint
from radio_arcade.wire import encode,decode

class Clock:
    def __init__(self):self.now=1000.
    def __call__(self):return self.now
    def advance(self,n):self.now+=n

def test_code_reconstructs_four_unlabeled_globus_markers_offline():
    for code,mode in [('5123','country'),('5ABC','prefix')]:
        assert mode_for_code(code)==mode
        markers=map_points(code)
        assert len(markers)==4 and [p['letter'] for p in markers]==list('ABCD')
        assert markers==map_points(code.lower())
        assert all(-90<=p['lat']<=90 and -180<=p['lon']<=180 for p in markers)
        assert not any('country' in m or 'answer' in m for m in markers)
        assert len({(m['lat'],m['lon']) for m in markers})==4
        assert code_hint(code)['game_key']=='geography'
        assert 'Globus Geography'==GAMES['geography'][0]
        assert all('Find' in clue_for(code,i) or 'Locate' in clue_for(code,i) for i in range(4))
        for index,p in enumerate(markers):
            assert marker_near(p['lat'],p['lon'],code)==chr(65+index)
        assert marker_near(90.,180.,code,max_distance_km=1) is None
        assert marker_near(1000,1000,code) is None


def test_geo_host_round_secret_not_derived_from_code(monkeypatch,tmp_path):
    from radio_arcade import live_games
    clock=Clock()
    host=LiveGames(tmp_path/'geo.db',clock)
    monkeypatch.setattr(live_games.secrets,'randbelow',lambda n:2)
    host.start(1,mode='fixed',game='geography')
    round=host.snapshot()['round']
    assert round['code'][0]=='5' and len(round['code'])==4
    assert 'answer' not in round['geo']
    assert 'country' not in round['geo']
    assert 'winners' not in round
    assert round['question']==clue_for(round['code'],2)
    assert [p['letter'] for p in round['geo']['markers']]==list('ABCD')
    assert round['choices']==['Map location '+x for x in 'ABCD']
    assert host.receive(decode(encode(submission('AG7SU',round['code'],'C'))))
    assert host.receive(decode(encode(submission('K7ABC',round['code'],'A'))))
    assert host.snapshot()['game']==[]
    host.close()
    host=LiveGames(tmp_path/'geo.db',clock)
    assert host.snapshot()['round']['question']==round['question']
    assert host.reveal()
    after=host.snapshot()
    assert after['round']['geo']['answer']==2
    assert after['round']['geo']['country']==markers_for_code(round['code'])[2].answer
    assert after['game']==[{'callsign':'AG7SU','points':100}]
    assert public_cue(after)['geography']['answer']==2
    assert 'answer' not in public_cue({'active':True,'round':round,'band':'40m'})['geography']
    host.close()


def test_party_votes_can_select_geography_then_change_band(tmp_path,monkeypatch):
    monkeypatch.setattr("radio_arcade.live_games.random.sample",lambda games,n:games[:n])
    clock=Clock();host=LiveGames(tmp_path/'party.db',clock)
    host.start(1,mode='party',bands=['20m','40m'],vote_minutes=1,reveal_seconds=1)
    host.reveal();clock.advance(1);assert host.tick()
    vote=host.snapshot()['round'];assert vote['game_key']=='game_vote'
    assert vote['choices']==['Amateur Radio Trivia','Minority Rules','Globus Geography','DX Challenge · Longest Check-In']
    assert host.receive(submission('K7ABC',vote['code'],'C'))
    clock.advance(60);host.tick();clock.advance(1);host.tick()
    band_vote=host.snapshot()['round'];assert band_vote['game_key']=='band_vote'
    assert host.receive(submission('K7ABC',band_vote['code'],'B'))
    clock.advance(60);host.tick();clock.advance(1);host.tick()
    geo=host.snapshot()
    assert geo['band']=='40m'
    assert geo['round']['game_key']=='geography'
    assert geo['round']['code'][0]=='5'
    assert geo['round']['geo']['mode'] in ('country','prefix')
    assert not host.receive(submission('K7ABC',vote['code'],'C'))
    host.close()


def test_same_packet_size_as_trivia_and_no_guess_rf_until_confirm():
    geo=encode(submission('AG7SU','5ABC','D'))
    old=encode(submission('AG7SU','1ABC','D'))
    assert len(geo)==len(old)
    assert decode(geo).session==0x5ABC
    assert decode(geo).payload==b'\x03'


def test_atlas_version_is_stable_for_published_four_hex_codes():
    """An atlas edit requires an explicit protocol/version migration."""
    assert map_points('5123')==[
        {'lat':-22.1,'lon':17.156,'letter':'A'},
        {'lat':39.502,'lon':-99.06,'letter':'B'},
        {'lat':-14.32,'lon':-170.78,'letter':'C'},
        {'lat':18.237,'lon':-66.479,'letter':'D'},
    ]
    assert map_points('5ABC')==[
        {'lat':8.0,'lon':-66.0,'letter':'A'},
        {'lat':20.6,'lon':-10.5,'letter':'B'},
        {'lat':-54.48,'lon':-37.08,'letter':'C'},
        {'lat':-15.97,'lon':-5.72,'letter':'D'},
    ]


def test_recent_geography_targets_and_clues_do_not_repeat_across_events(tmp_path,monkeypatch):
    from radio_arcade import live_games
    from radio_arcade.live_extended import reconstruct
    path=tmp_path/'variety.db'
    clock=Clock()
    host=LiveGames(path,clock)
    # Force the starting code toward the same map on every new event.
    monkeypatch.setattr(live_games,'new_typed_code',lambda key:0x548E)
    seen=[];prompts=[];codes=set()
    for i in range(45):
        host.start(1,mode='fixed',game='geography')
        r=host.snapshot()['round']
        assert r['code'] not in codes
        codes.add(r['code'])
        assert reconstruct(r['extended_code'])['prompt']==r['question']
        row=host.db.execute('SELECT correct FROM live_rounds WHERE code=?',(int(r['code'],16),)).fetchone()
        country=markers_for_code(r['code'])[row[0]].answer.casefold()
        assert country not in seen[-40:]
        assert r['question'] not in prompts[-40:]
        seen.append(country);prompts.append(r['question'])
        host.reveal();host.end()
        if i==20:
            host.close();host=LiveGames(path,clock)
    host.close()


def test_country_and_prefix_share_recent_target_history(tmp_path,monkeypatch):
    from radio_arcade import live_games
    host=LiveGames(tmp_path/'shared.db',Clock())
    # Locate the same target by country and prefix using real atlas codes.
    country_code=next(c for c in range(0x5000,0x5800) if any(m.answer=='Saudi Arabia' for m in markers_for_code(f'{c:04X}')))
    prefix_code=next(c for c in range(0x5800,0x6000) if any(m.clue=='HZ' for m in markers_for_code(f'{c:04X}')))
    marker=next(i for i,m in enumerate(markers_for_code(f'{country_code:04X}')) if m.answer=='Saudi Arabia')
    monkeypatch.setattr(live_games,'new_typed_code',lambda key:country_code)
    monkeypatch.setattr(live_games.secrets,'randbelow',lambda n:marker)
    host.start(1,game='geography')
    assert host.snapshot()['round']['question']=='Locate the country: Saudi Arabia'
    host.reveal();host.end()
    monkeypatch.setattr(live_games,'new_typed_code',lambda key:prefix_code)
    monkeypatch.setattr(live_games.secrets,'randbelow',lambda n:0)
    host.start(1,game='geography')
    r=host.snapshot()['round']
    row=host.db.execute('SELECT correct FROM live_rounds WHERE code=?',(int(r['code'],16),)).fetchone()
    assert markers_for_code(r['code'])[row[0]].answer!='Saudi Arabia'
    assert r['question']!='Find callsign prefix: HZ'
    host.close()
