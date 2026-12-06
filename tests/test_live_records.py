from radio_arcade.live_games import LiveGames,submission
from radio_arcade.live_dx import checkin_packet
from radio_arcade.live_feed_http import public_state
from radio_arcade.live_landing import landing_html

def test_records_span_events_and_count_unique_rounds(tmp_path):
    path=tmp_path/'records.db'
    h=LiveGames(path)
    h.start(60,game='trivia',mode='manual')
    r=h.snapshot()['round'];code=r['code']
    correct=h.db.execute('SELECT correct FROM live_rounds WHERE code=?',(int(code,16),)).fetchone()[0]
    p=submission('AG7SU',code,'ABCD'[correct],'CN85')
    assert h.receive(p,receiver='west',receiver_lat=45.5,receiver_lon=-123)
    assert h.receive(p,receiver='europe',receiver_lat=52.5,receiver_lon=13.4)
    assert not h.receive(p,receiver='europe',receiver_lat=52.5,receiver_lon=13.4)
    h.end()
    h.start(60,game='qrp',mode='manual')
    code=h.snapshot()['round']['code'];p=submission('N6XYZ',code,'A')
    assert h.receive(p,receiver='east',snr=-3.0)
    assert h.receive(p,receiver='east',snr=-10.2)
    assert h.receive(submission('AG7SU',code,'A'))
    h.reveal();h.next_round('dx_checkin')
    code=h.snapshot()['round']['code']
    assert h.receive(checkin_packet('AG7SU',code,'CN85'),receiver='west',receiver_lat=45.5,receiver_lon=-123)
    h.end()
    h.close();h=LiveGames(path)
    s=public_state(h.snapshot(include_records=True))
    assert not s['active']
    assert s['all_time_leaderboard'][0]['callsign']=='AG7SU'
    assert any(x['callsign']=='N6XYZ' for x in s['leaderboard'])
    a=s['records']['all_time'];e=s['records']['event']
    assert a['totals']=={'checkins':4,'stations':2,'rounds':3}
    assert e['totals']=={'checkins':3,'stations':2,'rounds':2}
    assert a['most_checkins'][0]=={'callsign':'AG7SU','value':3}
    assert e['most_checkins'][0]=={'callsign':'AG7SU','value':2}
    assert a['longest_distance'][0]['value']>5000
    assert a['lowest_snr']==[{'callsign':'N6XYZ','value':-10.2}]
    assert a['most_receivers'][0]=={'callsign':'AG7SU','value':2}
    assert 'CN85' not in str(s['records'])
    h.close()

def test_empty_records_and_page(tmp_path):
    h=LiveGames(tmp_path/'empty.db')
    s=public_state(h.snapshot(include_records=True))
    assert s['all_time_leaderboard']==[]
    assert s['records']['all_time']['lowest_snr']==[]
    page=landing_html()
    for label in ('All-time leaderboard','Longest distance','Lowest SNR','Most check-ins','Most SDRs'):
        assert label in page
    h.close()

def test_snr_from_all_games_and_votes_rejects_changed_answers(tmp_path):
    h=LiveGames(tmp_path/'all-snr.db')
    h.start(60,game='trivia',mode='manual')
    code=h.snapshot()['round']['code']
    assert h.receive(submission('AG7SU',code,'A'),receiver='west',snr=-4.0)
    h.receive(submission('AG7SU',code,'A'),receiver='west',snr=-12.5)
    assert not h.receive(submission('AG7SU',code,'B'),receiver='west',snr=-99)
    h.reveal();h.next_round('dx_checkin')
    code=h.snapshot()['round']['code']
    assert h.receive(checkin_packet('N6XYZ',code,'CN85'),receiver='west',snr=-15)
    assert not h.receive(checkin_packet('N6XYZ',code,'FN31'),receiver='west',snr=-99)
    h.end()
    h.start(60,mode='party',reveal_seconds=1)
    h.reveal()
    # Use a controlled clock to advance into voting.
    import time
    t=time.time()
    h.clock=lambda:t+10
    assert h.tick()
    code=h.snapshot()['round']['code']
    assert h.receive(submission('W7XYZ',code,'A'),snr=-18)
    s=public_state(h.snapshot(include_records=True))
    assert s['records']['all_time']['lowest_snr']==[
        {'callsign':'W7XYZ','value':-18.0},
        {'callsign':'N6XYZ','value':-15.0},
        {'callsign':'AG7SU','value':-12.5}]
    h.close()
