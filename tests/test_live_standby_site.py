"""Permanent live site: standby is real, latest completed results survive restart."""
from __future__ import annotations
import json
from urllib.request import urlopen
from datetime import datetime,timezone
from radio_arcade.live_games import LiveGames,submission
from radio_arcade.live_feed_http import FeedServer,public_state
from radio_arcade.live_landing import landing_html


def test_no_demo_questions_or_results_on_fresh_website(tmp_path,monkeypatch):
    monkeypatch.delenv('RADIO_ARCADE_LIVE_NEXT_SHOW_AT',raising=False)
    host=LiveGames(tmp_path/'permanent.sqlite3')
    state=public_state(host.snapshot())
    assert state['active'] is False
    assert state['recent_event'] is None
    assert state['schedule'] is None
    assert state['leaderboard']==[]
    assert state['previous_answer'] is None
    server=FeedServer(host.snapshot,port=0,stream_url='https://twitch.tv/tcarwash')
    try:
        base=f'http://127.0.0.1:{server.address[1]}'
        with urlopen(base+'/api/live/v1/state') as req:
            assert json.load(req)=={**state,'stream_url':'https://twitch.tv/tcarwash'}
        with urlopen(base+'/') as req:
            html=req.read().decode('utf-8')
            assert 'https://twitch.tv/tcarwash' in html
            assert 'Watch on Twitch' not in html # default label unless configured
            assert 'The Arcade Never Closes.' in html
            assert 'Between shows, still on the air.' in html
    finally:
        server.close();host.close()


def test_idle_remembers_completed_game_and_podium_but_not_unfinished_one(tmp_path):
    path=tmp_path/'live.db'
    host=LiveGames(path)
    host.start(1,game='trivia')
    round_=host.snapshot()['round']
    correct=host.db.execute('SELECT correct FROM live_rounds WHERE code=?',(int(round_['code'],16),)).fetchone()[0]
    assert host.receive(submission('AG7SU',round_['code'],'ABCD'[correct]))
    assert host.end()
    old=host.snapshot()['recent_event']
    assert old['leaders'][0]=={'callsign':'AG7SU','points':100}
    assert old['rounds']==1
    assert old['last_result']['question']==round_['question']
    state=public_state(host.snapshot())
    assert not state['active']
    assert state['previous_answer']==old['last_result']
    assert state['leaderboard'][0]['callsign']=='AG7SU'
    assert state['recent_event']['ended'] is not None
    host.close()
    host=LiveGames(path)
    assert public_state(host.snapshot())['recent_event']['leaders']==old['leaders']
    host.start(1,game='trivia')
    current=public_state(host.snapshot())
    assert current['active']
    assert 'winning_choices' not in current
    assert current['recent_event']['leaders'][0]['callsign']=='AG7SU'
    host.close()


def test_upcoming_show_is_optional_and_validated(monkeypatch):
    monkeypatch.setenv('RADIO_ARCADE_LIVE_NEXT_SHOW_AT','2026-12-12T18:30:00-08:00')
    monkeypatch.setenv('RADIO_ARCADE_LIVE_NEXT_SHOW_TITLE','Regional Relay')
    state=public_state({'active':False})
    assert state['schedule']['title']=='Regional Relay'
    assert datetime.fromtimestamp(state['schedule']['starts_at'],timezone.utc).isoformat()=='2026-12-13T02:30:00+00:00'
    monkeypatch.setenv('RADIO_ARCADE_LIVE_NEXT_SHOW_AT','in a few days')
    assert public_state({'active':False})['schedule'] is None
    monkeypatch.setenv('RADIO_ARCADE_LIVE_NEXT_SHOW_AT','2026-12-12T18:30:00')
    assert public_state({'active':False})['schedule'] is None


def test_page_escapes_stream_link_and_never_has_post_forms():
    html=landing_html('https://twitch.tv/tcarwash','Watch on Twitch')
    assert '<a class="watch" href="https://twitch.tv/tcarwash"' in html
    assert 'Next show starts in'.upper() in html.upper()
    assert '<form' not in html.lower()
    assert 'method="post"' not in html.lower()


def test_real_host_can_share_explicit_live_db_with_deployed_site(tmp_path,monkeypatch):
    from radio_arcade.service import ArcadeService
    from radio_arcade.store import SessionStore
    class DummyLink:
        supports_compact=False
        def send(self,frame):raise AssertionError('This test must send no RF')
        def close(self):pass
    path=tmp_path/'site.db'
    monkeypatch.setenv('RADIO_ARCADE_LIVE_DB',str(path))
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_ENABLED',raising=False)
    service=ArcadeService('AG7SU',DummyLink(),SessionStore(tmp_path/'client.db'))
    site=LiveGames(path)
    try:
        assert not site.snapshot()['active']
        service.live_games.start(1,game='trivia')
        assert site.snapshot()['active']
        assert public_state(site.snapshot())['round_code']==service.live_games.snapshot()['round']['code']
        service.live_games.end()
        assert public_state(site.snapshot())['recent_event']['rounds']==1
    finally:
        site.close()
        service.close()
