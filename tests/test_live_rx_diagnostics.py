from radio_arcade.live_dx import checkin_packet
from radio_arcade.live_games import LiveGames,submission
from radio_arcade.service import ArcadeService
from radio_arcade.wire import encode


def test_checkin_reports_accurate_reasons_and_not_stations_heard(tmp_path):
    host=LiveGames(tmp_path/'rx.db',clock=lambda:1000)
    host.start(1,game='dx_checkin')
    code=host.snapshot()['round']['code']
    logs=[]
    def do(packet,**kw):
        assert isinstance(host.receive(packet,diagnostic=lambda *x:logs.append(x),**kw),bool)
        return logs[-1]
    wrong='6AAA' if code!='6AAA' else '6AAB'
    assert do(checkin_packet('K7ABC',wrong,'CN85'))==('rejected','round_code_mismatch')
    assert do(checkin_packet('K7ABC',code,'CN85'))==('accepted','dx_checkin_unscored_missing_receiver_coordinates')
    assert do(checkin_packet('K7ABC',code,'CN85'))==('duplicate','dx_checkin_already_recorded')
    assert do(checkin_packet('K7ABC',code,'CN85'),receiver='kiwi1',band='40m',receiver_lat=45,receiver_lon=-122)==('accepted','dx_new_receiver_scored')
    assert do(checkin_packet('K7ABC',code,'CN85'),receiver='kiwi1',band='40m',receiver_lat=45,receiver_lon=-122)==('duplicate','dx_reception_already_recorded')
    assert host.snapshot()['round']['dx']['checked_in']==1
    assert host.snapshot()['round']['dx']['located']==1
    host.close()


def test_ingress_trace_file_has_group_and_rejection_reason(tmp_path,monkeypatch):
    import json
    trace_file=tmp_path/'live-ingress.log';monkeypatch.setenv('RADIO_ARCADE_RX_TRACE_FILE',str(trace_file))
    host=LiveGames(tmp_path/'live.db',clock=lambda:1000)
    host.start(1,game='dx_checkin')
    svc=object.__new__(ArcadeService)
    svc.live_games=host;svc.callsign='AG7SU';svc._emit=lambda *a,**k:None
    svc._last_rx_activity=0
    valid=checkin_packet('K7ABC',host.snapshot()['round']['code'],'CN85')
    svc.receive_frame(encode(valid),{'group':'RAGAMES','receiver_context':{'id':'SDR1','band':'40m','lat':45,'lon':-122}})
    lines=[json.loads(x.removeprefix('Arcade RX ')) for x in trace_file.read_text().splitlines()]
    assert [x['stage'] for x in lines]==['packet_decoded','accepted']
    assert all(x['group']=='RAGAMES' and x['callsign']=='K7ABC' for x in lines)
    assert lines[-1]['reason']=='dx_checkin_scored'
    svc.receive_frame(encode(submission('K2ABC','1ABC','A')),{'group':'D2G'})
    lines=[json.loads(x.removeprefix('Arcade RX ')) for x in trace_file.read_text().splitlines()]
    assert lines[-1]['stage']=='rejected' and lines[-1]['reason']=='round_code_mismatch'
    assert 'payload' not in trace_file.read_text()
    host.close()
