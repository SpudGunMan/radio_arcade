"""Standalone Gearshift keeps Ragtime ladder rules and only applies on ACK."""
import threading
import socket
import pytest
from radio_arcade.gearbox import parse_modes,best_modes,gears,short_names,valid_mode


DATA={
 'n10-fsk-r1/3': {'hz':200,'bps':32,'mod':'FSK','th':{'awgn':-12.5,'mpg':-10,'mpp':-7,'mpd':-4}},
 'n4-qpsk-r1/3':{'hz':500,'bps':72,'mod':'QPSK','th':{'awgn':-8,'mpg':-6,'mpp':-3,'mpd':2}},
 'w-qpsk-r2/3':{'hz':1200,'bps':300,'mod':'QPSK','th':{'awgn':-4,'mpg':-2,'mpp':2,'mpd':5}},
 'w48-16qam-r1/3':{'hz':2400,'bps':620,'mod':'QAM16','th':{'awgn':2,'mpg':4,'mpp':7,'mpd':10}},
 'w48-64l-r2/3':{'hz':2400,'bps':3000,'mod':'QAM64','th':{'awgn':13,'mpg':15,'mpp':18,'mpd':20}},
 'n4-ack-8f':{'hz':500,'bps':50,'mod':'FSK','th':{'awgn':-20}},
}


def test_ragtime_gear_ladder_and_names():
    modes=parse_modes(DATA)
    assert 'n4-ack-8f' not in modes
    assert gears(modes,'awgn',200)==['n10-fsk-r1/3']
    assert gears(modes,'awgn',500)==['n10-fsk-r1/3','n4-qpsk-r1/3']
    assert gears(modes,'awgn',2400)==list(modes)
    assert short_names(modes)['n10-fsk-r1/3']=='A32'
    assert short_names(modes)['n4-qpsk-r1/3'].endswith('72')
    for bad in ('ack-8f','n4-ack-8f','bad mode','MODE\nOFF',''):
        with pytest.raises(ValueError):valid_mode(bad)
    with pytest.raises(ValueError):gears(modes,'invalid',200)


def test_imported_map_handles_missing_thresholds_and_zero_bps():
    modes=parse_modes({**DATA,'unsupported':{'hz':2400,'bps':0,'th':{'awgn':4}},
                       'future':{'hz':500,'bps':111,'th':{'awgn':99,'mpg':-2}}})
    assert 'unsupported' not in modes
    assert 'awgn' not in modes['future']['th']
    assert 'future' in gears(modes,'mpg',500)


def test_gearshift_qt_dialog_never_transmits_on_selection(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from radio_arcade.gearshift_ui import GearshiftDialog
    app=QApplication.instance() or QApplication([])
    dialog=GearshiftDialog('n4-qpsk-r1/3',parse_modes(DATA))
    selected=[]
    dialog.mode_selected.connect(selected.append)
    assert dialog.table.rowCount()==5
    assert not selected
    dialog.table.selectRow(0)
    assert not selected
    dialog.apply.click()
    assert selected==['n10-fsk-r1/3']
    dialog.width.setCurrentIndex(dialog.width.findData(200))
    assert dialog.table.rowCount()==1
    dialog.close()


def test_live_data2g_mode_command_uses_shared_receive_queue_without_transmit():
    """Socket-level ACK and WRONG checks without contacting a radio."""
    from queue import Queue
    from radio_arcade.transport_factory import BroadcastConnection
    left,right=socket.socketpair()
    class Fake:
        closed=threading.Event()
        _command_send_lock=threading.Lock()
        _command_pending=None
        _tx_port=9
        _command=left
        modem_mode='n10-fsk-r1/3'
    fake=Fake()
    def run(ack):
        result=Queue()
        def job():
            try:result.put(BroadcastConnection.set_broadcast_mode(fake,'n4-qpsk-r1/3'))
            except Exception as e:result.put(e)
        thread=threading.Thread(target=job)
        thread.start()
        payload=right.recv(2048)
        assert payload==b'BCAST MODE 9 n4-qpsk-r1/3\r'
        fake._command_pending.put_nowait(ack)
        thread.join(2)
        assert not thread.is_alive()
        return result.get_nowait()
    try:
        assert run('OK')=='n4-qpsk-r1/3'
        assert fake.modem_mode=='n4-qpsk-r1/3'
        assert isinstance(run('WRONG'),RuntimeError)
        with pytest.raises(ValueError):BroadcastConnection.set_broadcast_mode(fake,'invalid mode')
    finally:left.close();right.close()


def test_standalone_gear_button_opens_qt_shifter_without_traffic(tmp_path,monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    monkeypatch.setenv('RADIO_ARCADE_HOME',str(tmp_path))
    from unittest.mock import patch
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QSettings
    from radio_arcade.desktop import ArcadeWindow
    from radio_arcade.settings import Settings
    from radio_arcade.gearshift_ui import GearshiftDialog
    app=QApplication.instance() or QApplication([])
    with patch('radio_arcade.desktop.QSettings',
               side_effect=lambda _o,_a:QSettings(str(tmp_path/'ui.ini'),QSettings.Format.IniFormat)):
        window=ArcadeWindow(Settings(callsign='AG7SU',transport='broadcast',
                                     broadcast_mode='n10-fsk-r1/3'))
        try:
            window.show();app.processEvents()
            assert window.gearshift_button.isEnabled()
            window.gearshift_button.click();app.processEvents()
            dialog=window._gearshift_dialog
            assert isinstance(dialog,GearshiftDialog) and dialog.isVisible()
            assert 'n10-fsk-r1/3' in dialog.status.text()
            assert window.engine is None  # UI only, no RF or network
            assert dialog.modes
            dialog.manual.setText('n4-qpsk-r1/3')
            assert dialog.apply.isEnabled()
        finally:
            window._gearshift_dialog.close();window.close();app.processEvents()


def test_raw_data2g_threshold_import():
    from radio_arcade.gearbox import default_modes
    bundled=default_modes()
    name=next(iter(bundled))
    raw={"channels":["mpg","awgn","mpp","mpd"],"modes":{name:[-2,-5,99,3],"unknown":[1,2,3,4]}}
    result=parse_modes(raw)
    assert result[name]["th"]=={"awgn":-5,"mpg":-2,"mpd":3}
    assert result[name]["bps"]==bundled[name]["bps"]
    assert "unknown" not in result
    with pytest.raises(ValueError,match="not an HF"):
        parse_modes({"channels":["static","flutter","mobile"],"modes":{name:[1,2,3]}})
