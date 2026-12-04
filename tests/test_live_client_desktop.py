"""Exercise the real standalone client submit controls with no on-air TX."""
import pytest
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication,QWidget,QPushButton,QInputDialog
from radio_arcade.live_desktop import show_live_games

class StubEngine:
    callsign='K7ABC'
    tx_enabled=True
    observer_mode=False
    def __init__(self):
        self.sent=[]
        self.live_games=self
    def snapshot(self):
        return {'active':False,'round':None,'game':[],'all_time':[],
                'mode':None,'band':None,'achievements':[]}
    def submit_live_answer(self,code,answer):self.sent.append((code,answer))


@pytest.mark.parametrize('code,expected_title,answer',[
    ('1a3b','Amateur Radio Trivia','B'),
    ('3abc','Vote: Next Game','C'),
    ('4f1c','Vote: Next Band','A'),
    ('12345678','Legacy / unrecognized game','D'),
])
def test_standalone_live_client_submits_once_after_explicit_confirmation(monkeypatch,code,expected_title,answer):
    app=QApplication.instance() or QApplication([])
    parent=QWidget();engine=StubEngine();parent.engine=engine
    show_live_games(parent)
    dialog=parent._live_dialog
    prompts=[]
    def get_text(*args,**kwargs):return code,True
    def get_item(*args,**kwargs):
        prompts.append((args[1],args[2]))
        return answer,True
    monkeypatch.setattr(QInputDialog,'getText',get_text)
    monkeypatch.setattr(QInputDialog,'getItem',get_item)
    send=next(btn for btn in dialog.findChildren(QPushButton) if btn.text()=='Submit answer / vote')
    assert send.isEnabled()
    assert engine.sent==[]
    send.click()
    assert expected_title in prompts[0][0]
    assert engine.sent==[(code.upper(),answer)]
    dialog.close();parent.close()


def test_cancel_and_invalid_code_cannot_transmit(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    app=QApplication.instance() or QApplication([])
    parent=QWidget();engine=StubEngine();parent.engine=engine
    show_live_games(parent)
    dialog=parent._live_dialog
    send=next(btn for btn in dialog.findChildren(QPushButton) if btn.text()=='Submit answer / vote')
    monkeypatch.setattr(QInputDialog,'getText',lambda *a,**k:('3ABC',True))
    monkeypatch.setattr(QInputDialog,'getItem',lambda *a,**k:('A',False))
    send.click()
    assert engine.sent==[]
    warned=[]
    monkeypatch.setattr(QInputDialog,'getText',lambda *a,**k:('ZZZZ',True))
    monkeypatch.setattr(QMessageBox,'warning',lambda *a,**k:warned.append(a))
    send.click()
    assert warned and engine.sent==[]
    dialog.close();parent.close()
