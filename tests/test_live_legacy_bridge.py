"""Optional legacy receive worker updates the same live host without RF sends."""
from __future__ import annotations
from unittest.mock import patch

from radio_arcade.live_dx import checkin_packet
from radio_arcade.ragtime_integration import RagtimeArcade
from radio_arcade.wire import encode


def test_legacy_bridge_is_read_only_and_closes_on_shutdown(monkeypatch,tmp_path):
    from ragtime_plugin import FakeRagtime,Plugin
    monkeypatch.setenv('RADIO_ARCADE_LEGACY_RX_ENABLED','1')
    monkeypatch.setenv('RADIO_ARCADE_LIVE_DB',str(tmp_path/'game.db'))
    created=[]
    class FakeListener:
        def __init__(self,callback,**kwargs):
            self.callback=callback;self.closed=False;created.append(self)
        def close(self):self.closed=True
    with patch('radio_arcade.live_legacy_listener.LegacyLiveListener',FakeListener):
        sdk=Plugin(app=1,name='Radio Arcade',version='0.3.3',max_data=240)
        host=FakeRagtime(call='AG7SU',app=1)
        bridge=RagtimeArcade(sdk,data_dir=tmp_path,enable_web=False)
        host.attach(sdk);host.pump()
        assert len(created)==1
        assert bridge.engine is not None
        bridge.engine.live_games.start(1,game='dx_checkin')
        code=bridge.engine.live_games.snapshot()['round']['code']
        before=len(host.sent)
        created[0].callback(encode(checkin_packet('K7ABC',code,'CN85')),{'group':'RAGAMES'})
        assert bridge.engine.live_games.snapshot()['round']['dx']['checked_in']==1
        assert len(host.sent)==before  # receive-only path never keys the radio
        sdk.stop();host.pump()
        assert created[0].closed
