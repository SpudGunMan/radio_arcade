"""Optional public landing, privacy allowlist and strictly read-only methods."""
import json
import os
import time
from urllib.error import HTTPError
from urllib.request import Request,urlopen
import pytest
from radio_arcade.live_games import LiveGames
from radio_arcade.live_feed_http import FeedServer,public_state,start_from_env,enabled
from radio_arcade.live_landing import landing_html,stream_href
from radio_arcade.live_feed_client import normalize_url,LiveFeedFollower


@pytest.fixture
def feed(tmp_path):
    host=LiveGames(tmp_path/'live.db')
    host.start(1,game='trivia')
    receiver=lambda:dict(receiver='Test SDR',country='Germany',grid='JO62',
                         lat=52.5,lon=13.4,band='20m')
    server=FeedServer(host.snapshot,receiver,port=0,stream_url='https://example.org/watch')
    try:yield host,server,'http://127.0.0.1:'+str(server.address[1])
    finally:server.close();host.close()


def test_server_disabled_by_default_and_enabling_is_explicit(monkeypatch):
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_ENABLED',raising=False)
    assert not enabled()
    assert start_from_env(lambda:{}) is None
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_ENABLED','1')
    assert enabled()
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_PORT','0')
    server=start_from_env(lambda:{'active':False,'last_result':None})
    assert server.address[0]=='127.0.0.1'
    server.close()


def test_landing_is_read_only_with_watch_link_and_live_state(feed):
    host,server,base=feed
    with urlopen(base+'/') as response:
        page=response.read().decode('utf-8')
        assert response.status==200
        assert response.headers['Cache-Control']=='no-store, max-age=0'
        assert 'Content-Security-Policy' in response.headers
    assert '<a class="watch" href="https://example.org/watch"' in page
    assert 'RADIO ARCADE' in page
    assert 'Previous answer' in page and 'Join current show' not in page
    assert "fetch('/api/live/v1/state'" in page
    with urlopen(base+'/api/live/v1/state') as response:
        state=json.load(response)
    assert state['active'] and state['round_code'].startswith('1')
    assert state['extended_code'].startswith(state['round_code']+'-')
    assert state['prompt']==host.snapshot()['round']['question']
    assert state['receiver']['country']=='Germany' and state['receiver']['grid']=='JO62'
    assert 'correct' not in state and 'password' not in page
    assert state['state']=='open' and 'winning_choices' not in state
    assert 'lat' not in state['receiver'] and 'lon' not in state['receiver']
    for method in ('POST','PUT','PATCH','DELETE','OPTIONS'):
        with pytest.raises(HTTPError) as err:urlopen(Request(base+'/api/live/v1/state',method=method),timeout=3)
        assert err.value.code==405
    for path in ('/foo','/admin','/api/live/v1/start','/api/live/v1/submit'):
        with pytest.raises(HTTPError) as err:urlopen(base+path,timeout=3)
        assert err.value.code==404


def test_after_reveal_answers_are_public_and_old_is_preserved(feed):
    host,server,base=feed
    host.reveal()
    with urlopen(base+'/api/live/v1/state') as response:state=json.load(response)
    assert state['state']=='revealed'
    assert state['winning_choices']
    assert state['previous_answer']['answer']
    assert state['previous_answer']['code']==state['round_code']


def test_feed_sanitizes_dx_self_reported_grid(tmp_path):
    host=LiveGames(tmp_path/'dx.db');host.start(1,game='dx_checkin')
    from radio_arcade.live_dx import checkin_packet
    code=host.snapshot()['round']['code']
    host.receive(checkin_packet('AG7SU',code,'CN85'),receiver='Berlin',band='20m',
                 receiver_lat=52.5,receiver_lon=13.4)
    state=public_state(host.snapshot(),{'receiver':'Berlin','lat':52.5,'lon':13.4})
    leader=state['dx']['leaders'][0]
    assert 'grid' not in leader and 'receiver_lat' not in leader
    assert 'grid' not in state['dx'] and 'lat' not in state['receiver']
    assert leader['callsign']=='AG7SU' and leader['km']>8000
    host.close()


def test_stream_link_validation_and_escaping():
    assert stream_href('javascript:alert(1)') is None
    assert stream_href('data:text/html,x') is None
    assert stream_href('https://user:pass@example.com') is None
    assert 'href="javascript:' not in landing_html('javascript:alert(1)')
    assert 'New here? Play along on the radio' in landing_html('javascript:alert(1)')
    assert 'Watch Live' in landing_html('https://example.org/watch')
    assert '" onmouseover="' not in landing_html('https://example.org/?x=" onmouseover="alert(1)')
    assert 'href="https://example.org/?x=&quot; onmouseover=&quot;alert(1)"' in landing_html('https://example.org/?x=" onmouseover="alert(1)')


def test_readonly_follower_runs_in_background_and_preserves_rf_separation(feed):
    host,server,base=feed
    assert normalize_url(base)==base+'/api/live/v1/state'
    assert normalize_url(base+'/api/live/v1/state')==base+'/api/live/v1/state'
    assert normalize_url('javascript:alert(1)') is None
    follower=LiveFeedFollower(base,interval=.15)
    try:
        for i in range(30):
            if follower.current():break
            time.sleep(.05)
        assert follower.current() is not None
        assert follower.current()['round_code']==host.snapshot()['round']['code']
        assert follower.current()['extended_code']==host.snapshot()['round']['extended_code']
        assert follower.current()['state']=='open'
        host.reveal()
        for i in range(30):
            if follower.current().get('state')=='revealed':break
            time.sleep(.05)
        assert follower.current()['state']=='revealed'
    finally:follower.close()
