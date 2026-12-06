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
    assert host.snapshot()['round']['battle']=={'participants':{'Cyan':1,'Amber':1}}
    host.reveal()
    d=host.snapshot()
    assert d['round']['battle']['winners']==['Amber']
    assert d['game']==[{'callsign':'AG7SU','points':100}]
    assert d['profiles']['AG7SU']['team_wins']==1
    assert 'winning_choices' not in public_cue(d)
    host.close()
