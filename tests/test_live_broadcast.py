"""Broadcast model and real Qt rendering: no SDR, browser or RF required."""
import json
import time
import pytest
from radio_arcade.live_broadcast import presentation_model, BroadcastCanvas, DemoSource
from radio_arcade.live_games import LiveGames, submission
from radio_arcade.live_receivers import read_status
from radio_arcade.service import ArcadeService
from radio_arcade.wire import encode


def test_broadcast_model_does_not_fabricate_switch(tmp_path):
    now=1000
    event=LiveGames(tmp_path/'live.db',clock=lambda:now)
    event.start(1,mode='party',vote_minutes=1,reveal_seconds=2)
    event.reveal(); event.clock=lambda:1002;event.tick()
    event.receive(submission('K7ABC',event.snapshot()['round']['code'],'A'))
    snapshot=event.snapshot()
    display=presentation_model(snapshot,{'receiver':'Test SDR','state':'kiwi_requested'},1002)
    assert display['label']=='VOTE CLOSES'
    assert display['timer']=='01:00'
    assert display['total']==1
    assert display['leaders']==[0]
    assert display['switch'] is None
    assert display['receiver']=='Test SDR'
    status={'receiver':'Test SDR','state':'kiwi_requested','next_receiver':'Other SDR',
            'jump_at':1030.25}
    assert presentation_model(snapshot,status,1002)['switch']['label']=='00:29'
    event.close()


def test_ingress_reads_local_status_and_not_player_claims(tmp_path,monkeypatch):
    now=time.time()
    live=LiveGames(tmp_path/'live.db')
    live.start(5)
    svc=object.__new__(ArcadeService)
    svc.callsign='AG7SU';svc.live_games=live;svc._emit=lambda *a,**k:None
    path=tmp_path/'rx-status.json'
    def publish(receiver,frequency,state='kiwi_requested'):
        path.write_text(json.dumps({'state':state,'visit':'test-visit','receiver_id':receiver,'receiver':receiver,
            'frequency_khz':frequency,'started_at':now-10,'jump_at':now+300}))
    publish('rx-1',7110)
    monkeypatch.setenv('RADIO_ARCADE_RECEIVER_STATUS_FILE',str(path))
    raw=encode(submission('K7ABC',live.snapshot()['round']['code'],'A'))
    svc.receive_frame(raw)
    svc.receive_frame(raw)
    publish('rx-2',14100)
    svc.receive_frame(raw)
    assert [x['title'] for x in live.snapshot()['achievements']].count('New SDR')==2
    assert [x['detail'] for x in live.snapshot()['achievements'] if x['title']=='New band']==['40m','20m']
    assert len(live.snapshot()['round']['entries'])==1
    publish('rx-3',146520,'kiwi_connecting')
    svc.receive_frame(raw)
    assert len(live.snapshot()['achievements'])==6
    live.close()


def test_qt_broadcast_render(monkeypatch):
    qt=pytest.importorskip('PySide6')
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication
    app=QApplication.instance() or QApplication([])
    demo=DemoSource()
    board=BroadcastCanvas(demo.snapshot,demo.receiver,demo=True)
    board.resize(1280,720)
    board.show();app.processEvents()
    frame=QImage(1280,720,QImage.Format.Format_RGB32)
    board.render(frame)
    assert not hasattr(board,'_last_draw_error'),getattr(board,'_last_draw_error',None)
    assert frame.pixelColor(100,100)!=frame.pixelColor(950,600)
    board.close()
