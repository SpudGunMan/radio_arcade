from radio_arcade.live_games import LiveGames,submission
from radio_arcade.live_progression import team_for,multiplier,barricade
from radio_arcade.live_cues import public_cue
from radio_arcade.live_extended import reconstruct
from radio_arcade.live_presentation import ReceptionCelebration

def test_distance_retries_and_badges(tmp_path):
    path=tmp_path/'live.db'
    host=LiveGames(path);host.start(60,mode='manual')
    r=host.snapshot()['round'];code=r['code']
    correct=host.db.execute('SELECT correct FROM live_rounds WHERE code=?',(int(code,16),)).fetchone()[0]
    p=submission('AG7SU',code,'ABCD'[correct],'CN85')
    feed=ReceptionCelebration();feed.update(host.snapshot())
    assert host.receive(p,receiver='local',band='40m',receiver_lat=45.5,receiver_lon=-123)
    assert feed.update(host.snapshot())[3]['km']==0
    assert host.receive(p,receiver='distant',band='20m',receiver_lat=52.5,receiver_lon=13.4)
    assert not host.receive(p,receiver='distant',band='20m',receiver_lat=52.5,receiver_lon=13.4)
    assert not host.receive(submission('AG7SU',code,'ABCD'[correct],'FN31'),receiver='far',receiver_lat=0,receiver_lon=0)
    assert host.receive(submission('N6XYZ',code,'ABCD'[correct]))
    r=host.snapshot()['round']
    km=r['entries'][0]['km']
    assert km>5000 and r['entries'][0]['multiplier']==multiplier(km)
    host.reveal()
    data=host.snapshot()
    assert data['game']==[{'callsign':'AG7SU','points':round(100*multiplier(km))},{'callsign':'N6XYZ','points':100}]
    assert data['last_result']['awards']==data['game']
    assert {b['id'] for b in data['profiles']['AG7SU']['badges']}=={'first-contact','long-haul'}
    assert data['profiles']['AG7SU']['team']=='Amber'
    host.close();host=LiveGames(path)
    assert host.snapshot()['game']==data['game']
    host.close()

def test_barricade_end_to_end(tmp_path):
    assert team_for('EA8/AG7SU/P')=='Amber'
    assert team_for('N6XYZ-767')=='Cyan'
    assert team_for('AG7SU')=='Amber'
    assert not barricade([('AG7SU',1)])['winners']
    host=LiveGames(tmp_path/'team.db')
    host.start(60,game='barricade')
    r=host.snapshot()['round'];code=r['code']
    assert code.startswith('7') and reconstruct(r['extended_code'])['choices']==['Build','Attack','Repair','Scout']
    assert host.receive(submission('AG7SU',code,'B'))
    assert not host.receive(submission('AG7SU',code,'A'))
    assert host.receive(submission('N6XYZ',code,'D'))
    battle=host.snapshot()['round']['battle']
    assert battle['teams']=={'Cyan':[0,0,0,1],'Amber':[0,1,0,0]}
    assert battle['health']=={'Cyan':35,'Amber':100}
    host.reveal()
    d=host.snapshot()
    assert d['round']['battle']['winners']==['Amber']
    assert d['game']==[{'callsign':'AG7SU','points':100}]
    assert d['profiles']['AG7SU']['team_wins']==1
    assert 'winning_choices' not in public_cue(d)
    host.close()

def test_qrp_lowest_snr_retry_and_unknown(tmp_path):
    import math
    from radio_arcade.wire import encode
    from radio_arcade.service import ArcadeService
    host=LiveGames(tmp_path/'qrp.db')
    host.start(60,game='qrp')
    r=host.snapshot()['round'];code=r['code']
    assert code.startswith('8') and reconstruct(r['extended_code'])['choices']==['Check in']
    p=submission('AG7SU',code,'A')
    assert host.receive(p,receiver='sdr1',band='40m',snr=-2.5)
    assert host.receive(p,receiver='sdr1',band='40m',snr=-12.25)
    assert not host.receive(p,receiver='sdr1',band='40m',snr=-5)
    assert not host.receive(p,receiver='sdr1',band='40m',snr=-12.25)
    assert host.receive(submission('N6XYZ',code,'A'),snr=None)
    assert not host.receive(submission('N6XYZ',code,'B'),snr=-99)
    assert not host.receive(submission('N6XYZ',code,'A'),snr=float('nan'))
    assert not host.receive(submission('N6XYZ',code,'A'),snr=True)
    svc=object.__new__(ArcadeService)
    svc.callsign='HOST';svc.live_games=host;svc._emit=lambda *a,**kw:None
    svc.receive_frame(encode(submission('K1ABC',code,'A')),ref={'snr':-9.5})
    r=host.snapshot()['round']
    assert r['qrp']['checked_in']==3 and r['qrp']['measured']==2
    assert [x['snr'] for x in r['qrp']['leaders']]==[-12.25,-9.5]
    assert host.reveal()
    assert host.snapshot()['game']==[{'callsign':'AG7SU','points':100}]
    assert 'winning_choices' not in public_cue(host.snapshot())
    assert not host.receive(p,snr=-20)
    host.close()

def test_four_random_games_and_no_vote_fallback(tmp_path,monkeypatch):
    monkeypatch.setattr("radio_arcade.live_games.ROTATION_PAUSED",frozenset())
    from radio_arcade.live_games import GAMES
    from radio_arcade.live_extended import reconstruct
    from radio_arcade import live_games
    t=[1000]
    host=LiveGames(tmp_path/'vote.db',lambda:t[0])
    host.start(1,mode='party',reveal_seconds=1)
    code=host.snapshot()['round']['code']
    assert host.receive(submission('AG7SU',code,'A'))
    assert host.receive(submission('N6XYZ',code,'A'))
    selected=['minority','dx_checkin','barricade','qrp']
    def sample(population,n):
        assert population==list(GAMES) and n==4
        return selected[::-1]
    monkeypatch.setattr(live_games.random,'sample',sample)
    host.reveal();t[0]+=2;assert host.tick()
    r=host.snapshot()['round']
    assert r['choices']==[GAMES[key][0] for key in selected]
    assert reconstruct(r['extended_code'])['choices']==r['choices']
    seen=[]
    def choice(items):
        seen.append(list(items));return items[-1]
    monkeypatch.setattr(live_games.random,'choice',choice)
    host.reveal()
    assert seen==[[0,1,2,3]]
    assert host.snapshot()['round']['winners']==[3]
    t[0]+=2;assert host.tick()
    assert host.snapshot()['round']['game_key']=='qrp'
    host.close()

def test_team_ballot_requires_recent_both_teams(tmp_path,monkeypatch):
    monkeypatch.setattr("radio_arcade.live_games.ROTATION_PAUSED",frozenset())
    from radio_arcade.live_games import GAMES,TEAM_ACTIVITY_SECONDS
    from radio_arcade.live_dx import checkin_packet
    t=[10000.]
    host=LiveGames(tmp_path/'teams.db',lambda:t[0])
    host.start(120,mode='party',game='dx_checkin',reveal_seconds=1)
    code=host.snapshot()['round']['code']
    assert host.receive(checkin_packet('AG7SU',code,'CN85'))
    assert 'barricade' not in host._eligible_games(host._event()['id'])
    assert host.receive(checkin_packet('N6XYZ',code,'FN31'))
    assert 'barricade' in host._eligible_games(host._event()['id'])
    t[0]+=TEAM_ACTIVITY_SECONDS+1
    # Valid duplicate refreshes presence but not scores; changed grid doesn't.
    assert not host.receive(checkin_packet('AG7SU',code,'CN85'))
    assert not host.receive(checkin_packet('N6XYZ',code,'PM95'))
    assert 'barricade' not in host._eligible_games(host._event()['id'])
    monkeypatch.setattr('radio_arcade.live_games.random.sample',lambda games,n:games[-n:])
    host.reveal();t[0]+=2;assert host.tick()
    r=host.snapshot()['round']
    assert len(r['choices'])==4 and GAMES['barricade'][0] not in r['choices']
    host.close()

def test_team_expires_during_vote_and_band_intermission(tmp_path,monkeypatch):
    monkeypatch.setattr("radio_arcade.live_games.ROTATION_PAUSED",frozenset())
    from radio_arcade.live_games import GAMES,TEAM_ACTIVITY_SECONDS
    t=[10000.]
    host=LiveGames(tmp_path/'teams.db',lambda:t[0])
    host.start(120,mode='party',game='trivia',bands=['40m','20m'],vote_minutes=120,reveal_seconds=1)
    code=host.snapshot()['round']['code']
    assert host.receive(submission('AG7SU',code,'A'))
    assert host.receive(submission('N6XYZ',code,'A'))
    monkeypatch.setattr('radio_arcade.live_games.random.sample',lambda games,n:games[-n:])
    host.reveal();t[0]+=2;assert host.tick()
    r=host.snapshot()['round']
    i=r['choices'].index(GAMES['barricade'][0])
    t[0]+=TEAM_ACTIVITY_SECONDS+1
    # Only Amber votes: Cyan is now stale. Even a vote for Barricade cannot select it.
    assert host.receive(submission('AG7SU',r['code'],'ABCD'[i]))
    host.reveal()
    assert host._event()['game_key']!='barricade'
    host.close()

def test_team_winner_rechecked_before_round(tmp_path,monkeypatch):
    monkeypatch.setattr("radio_arcade.live_games.ROTATION_PAUSED",frozenset())
    from radio_arcade.live_games import GAMES,TEAM_ACTIVITY_SECONDS
    t=[10000.]
    host=LiveGames(tmp_path/'teams.db',lambda:t[0])
    host.start(120,mode='party',game='trivia',bands=['40m','20m'],vote_minutes=120,reveal_seconds=1)
    code=host.snapshot()['round']['code']
    for call in ('AG7SU','N6XYZ'):assert host.receive(submission(call,code,'A'))
    monkeypatch.setattr('radio_arcade.live_games.random.sample',lambda games,n:games[-n:])
    host.reveal();t[0]+=2;host.tick()
    r=host.snapshot()['round'];i=r['choices'].index(GAMES['barricade'][0])
    assert host.receive(submission('AG7SU',r['code'],'ABCD'[i]))
    host.reveal();assert host._event()['game_key']=='barricade'
    t[0]+=2;host.tick()
    assert host.snapshot()['round']['game_key']=='band_vote'
    t[0]+=TEAM_ACTIVITY_SECONDS+1
    host.reveal();t[0]+=2;host.tick()
    assert host.snapshot()['round']['game_key']!='barricade'
    assert host.snapshot()['round']['title'] in r['choices']
    host.close()

def test_paused_barricade_stays_manual_only(tmp_path,monkeypatch):
    from radio_arcade.live_games import GAMES
    t=[10000.]
    host=LiveGames(tmp_path/'pause.db',lambda:t[0])
    host.start(1,mode='party',game='trivia',reveal_seconds=1)
    code=host.snapshot()['round']['code']
    for call in ('AG7SU','N6XYZ'):
        assert host.receive(submission(call,code,'A'))
    eligible=host._eligible_games(host._event()['id'])
    assert set(eligible)==set(GAMES)-{'barricade'}
    assert 'qrp' in eligible
    monkeypatch.setattr('radio_arcade.live_games.random.sample',lambda games,n:games[-n:])
    host.reveal();t[0]+=2;assert host.tick()
    r=host.snapshot()['round']
    assert len(r['choices'])==4
    assert GAMES['qrp'][0] in r['choices']
    assert GAMES['barricade'][0] not in r['choices']
    # Even a previously announced ballot cannot start a paused game.
    host.db.execute("UPDATE live_rounds SET options=?,choices=? WHERE code=?",
        ('["trivia","barricade","qrp","minority"]',
         '["Trivia","Barricade","QRP","Minority"]',int(r['code'],16)))
    assert host.receive(submission('AG7SU',r['code'],'B'))
    host.reveal()
    assert host._event()['game_key']!='barricade'
    host.end();host.start(1,mode='manual',game='barricade')
    assert host.snapshot()['round']['game_key']=='barricade'
    host.close()

def test_badge_legend_matches_earned_catalog():
    from radio_arcade.live_progression import BADGES,badge_guide
    from radio_arcade.live_landing import landing_html
    guide=badge_guide()
    assert {b['id'] for b in guide}=={x[0] for x in BADGES}
    page=landing_html()
    assert 'What do the badges mean?' in page
    for b in guide:
        assert b['title'] in page and b['requirement'] in page

def test_new_game_ballot_public_feed_keeps_old_clients_compatible(tmp_path,monkeypatch):
    from radio_arcade.live_feed_http import public_state
    t=[1000.]
    host=LiveGames(tmp_path/'compat.db',lambda:t[0])
    host.start(1,mode='party',reveal_seconds=1)
    monkeypatch.setattr('radio_arcade.live_games.random.sample',lambda games,n:games[-n:])
    host.reveal();t[0]+=2;assert host.tick()
    snap=host.snapshot()
    assert snap['round']['extended_code']
    assert reconstruct(snap['round']['extended_code'])['choices']==snap['round']['choices']
    cue=public_state(snap)
    assert cue['extended_code'] is None
    assert cue['round_code']==snap['round']['code']
    assert cue['options']==snap['round']['choices']
    host.close()
