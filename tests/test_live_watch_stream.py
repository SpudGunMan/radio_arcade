from types import SimpleNamespace
from radio_arcade.live_feed_hosts import selected_stream_url
from radio_arcade.live_feed_http import public_state
from radio_arcade.live_landing import stream_href


def test_stream_metadata_available_even_in_standby():
    state=public_state({'active':False},stream_url='https://twitch.tv/tcarwash')
    assert not state['active']
    assert state['stream_url']=='https://twitch.tv/tcarwash'


def test_selected_stream_respects_host_and_rejects_unsafe_links():
    host=SimpleNamespace(selected='@ag7su',current=lambda:None)
    assert selected_stream_url(host)=='https://twitch.tv/tcarwash'
    host.selected='Club'
    assert selected_stream_url(host) is None
    host.current=lambda:{'active':False,'stream_url':'https://example.org/watch'}
    assert selected_stream_url(host)=='https://example.org/watch'
    host.selected=''
    assert selected_stream_url(host) is None
    host.selected='Club'
    for bad in ('javascript:alert(1)','file:///etc/passwd','https://user:secret@example.org',42,'https://host:bad','https://host\\evil'):
        host.current=lambda:{'stream_url':bad}
        assert selected_stream_url(host) is None
        assert stream_href(bad) is None
