import json
from radio_arcade.live_receivers import band_of,read_status,receiver_context,next_switch
from radio_arcade.live_games import LiveGames,submission
from radio_arcade.wire import encode

def test_frequency_bands():
    assert band_of(7110)=='40m'
    assert band_of('14100')=='20m'
    assert band_of(146520)=='2m'
    assert band_of(443500)=='70cm'
    assert band_of(90000) is None
    assert band_of(float('nan')) is None
    assert band_of(True) is None

def test_provenance_only_for_active_local_receiver(tmp_path):
    path=tmp_path/'status.json';now=1000
    valid=dict(state='kiwi_requested',visit='session-001',receiver_id='kiwi-01',receiver='Receiver One',country='US',
               frequency_khz=7110,jump_at=1100,started_at=900,next_receiver='Receiver Two')
    path.write_text(json.dumps(valid))
    assert receiver_context(path,now)=={'id':'kiwi-01','band':'40m'}
    assert next_switch(read_status(path,now),now)=={'seconds':100,'label':'01:40','next':'Receiver Two','planned':True}
    for state in ('kiwi_connecting','kiwi_handoff','idle','starting'):
        path.write_text(json.dumps({**valid,'state':state}))
        assert receiver_context(path,now)=={}
    path.write_text(json.dumps(valid))
    assert receiver_context(path,1200)=={}
    assert next_switch(read_status(path,1200),1200) is None
    path.write_text('{'*17000)
    assert receiver_context(path,now)=={}
    assert receiver_context(tmp_path/'missing.json',now)=={}

def test_receptions_deduplicated_using_local_context(tmp_path):
    host=LiveGames(tmp_path/'live.db',clock=lambda:1000.)
    host.start(20)
    call='K1ABC';code=host.snapshot()['round']['code']
    frame=encode(submission(call,code,'A'))
    from radio_arcade.wire import decode
    packet=decode(frame)
    assert host.receive(packet,**{'receiver':'sdr-a','band':'40m'})
    assert not host.receive(packet,**{'receiver':'sdr-a','band':'40m'})
    assert host.receive(packet,**{'receiver':'sdr-b','band':'20m'})
    assert len(host.snapshot()['round']['entries'])==1
    assert [x['title'] for x in host.snapshot()['achievements']].count('New SDR')==2
    host.close()
