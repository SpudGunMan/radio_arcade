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


def test_standalone_geography_opens_map_and_requires_confirmation(monkeypatch):
    from radio_arcade import live_geo_client
    app=QApplication.instance() or QApplication([])
    parent=QWidget();engine=StubEngine();parent.engine=engine
    show_live_games(parent)
    dialog=parent._live_dialog
    sent=[]
    monkeypatch.setattr(QInputDialog,'getText',lambda *a,**k:('5123',True))
    def pick(d,code):
        from radio_arcade.live_geography import map_points
        assert [x['letter'] for x in map_points(code)]==list('ABCD')
        assert not engine.sent
        sent.append('opened')
        return 'C'
    monkeypatch.setattr(live_geo_client,'show_live_geo_choices',pick)
    send=next(b for b in dialog.findChildren(QPushButton) if b.text()=='Submit answer / vote')
    send.click()
    assert sent==['opened'] and engine.sent==[('5123','C')]
    monkeypatch.setattr(live_geo_client,'show_live_geo_choices',lambda *a:None)
    send.click()
    assert engine.sent==[('5123','C')]
    dialog.close();parent.close()


def test_geo_map_chooser_does_not_auto_transmit():
    from radio_arcade.live_geo_client import GeoChoicesDialog
    from radio_arcade.live_geo_map import point_xy,marker_from_xy
    from radio_arcade.live_geography import map_points
    app=QApplication.instance() or QApplication([])
    dialog=GeoChoicesDialog('5ABC');dialog.show();app.processEvents()
    assert dialog.choice is None and not dialog.send.isEnabled()
    for i,letter in enumerate('ABCD'):
        point=map_points('5ABC')[i]
        xy=point_xy(point['lat'],point['lon'],dialog.map._rect())
        assert marker_from_xy(xy.x(),xy.y(),dialog.map._rect(),dialog.map.markers)==letter
    assert marker_from_xy(-50,-50,dialog.map._rect(),dialog.map.markers) is None
    dialog.select('A')
    assert dialog.choice=='A' and dialog.send.isEnabled()
    dialog.reject()
    assert dialog.result()==dialog.DialogCode.Rejected
    dialog.close()


def test_standalone_dx_checkin_requires_explicit_opt_in(monkeypatch):
    from radio_arcade import live_dx_client
    app=QApplication.instance() or QApplication([])
    parent=QWidget();engine=StubEngine();parent.engine=engine
    engine.checkins=[]
    engine.submit_live_checkin=lambda code,grid:engine.checkins.append((code,grid))
    show_live_games(parent);dialog=parent._live_dialog
    monkeypatch.setattr(QInputDialog,'getText',lambda *a,**k:('6B7E',True))
    called=[]
    def pick(d,code,e):
        called.append(code)
        assert engine.checkins==[]
        return 'CN85',False
    monkeypatch.setattr(live_dx_client,'ask_dx_checkin',pick)
    send=next(x for x in dialog.findChildren(QPushButton) if x.text()=='Submit answer / vote')
    send.click()
    assert called==['6B7E'] and engine.checkins==[('6B7E','CN85')]
    monkeypatch.setattr(live_dx_client,'ask_dx_checkin',lambda *a:None)
    send.click()
    assert engine.checkins==[('6B7E','CN85')]
    dialog.close();parent.close()


def test_dx_client_grid_input_and_explicit_remember(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QMessageBox
    from radio_arcade.live_dx_client import DXCheckinDialog
    from radio_arcade.live_dx_profile import remembered_grid,save_grid,clear_grid
    app=QApplication.instance() or QApplication([])
    e=SimpleNamespace(callsign='AG7SU',store=SimpleNamespace(path=tmp_path/'arcade.db'))
    assert remembered_grid(e)==''
    dialog=DXCheckinDialog('6ABC',e)
    assert not dialog.checkbox.isChecked()
    assert dialog.grid is None
    warns=[]
    monkeypatch.setattr(QMessageBox,'warning',lambda *a:warns.append(a))
    dialog.field.setText('INVALID')  # Qt truncates to 4 characters.
    dialog.accept()
    assert warns and dialog.grid is None
    dialog.field.setText('cn85')
    dialog.checkbox.setChecked(True)
    dialog.accept()
    assert dialog.grid=='CN85' and dialog.remember
    assert remembered_grid(e)==''  # Not stored by dialog itself.
    save_grid(e,dialog.grid)
    assert remembered_grid(e)=='CN85'
    other=DXCheckinDialog('6ABC',e)
    assert other.field.text()=='CN85'
    assert not other.checkbox.isChecked()
    other.reject()
    clear_grid(e)
    assert remembered_grid(e)==''


def test_extended_trivia_uses_local_question_and_big_choice_buttons(monkeypatch):
    from radio_arcade import live_choice_client
    from radio_arcade.live_extended import reconstruct
    from radio_arcade.live_games import LiveGames
    app=QApplication.instance() or QApplication([])
    host=LiveGames(':memory:');host.start(1,game='trivia')
    extended=host.snapshot()['round']['extended_code']
    parent=QWidget();engine=StubEngine();parent.engine=engine
    show_live_games(parent)
    dialog=parent._live_dialog
    monkeypatch.setattr(QInputDialog,'getText',lambda *args,**kwargs:(extended,True))
    called=[]
    def choose(parent,code,challenge):
        assert code==extended
        assert challenge==reconstruct(extended)
        called.append(challenge['prompt'])
        assert engine.sent==[]
        return 'B'
    monkeypatch.setattr(live_choice_client,'ask_live_choice',choose)
    send=next(b for b in dialog.findChildren(QPushButton) if b.text()=='Submit answer / vote')
    send.click()
    assert called and engine.sent==[(extended,'B')]
    dialog.close();parent.close();host.close()


def test_extended_geo_shows_clue_in_local_map_without_extra_rf(monkeypatch):
    from radio_arcade import live_geo_client
    from radio_arcade.live_games import LiveGames
    app=QApplication.instance() or QApplication([])
    host=LiveGames(':memory:');host.start(1,game='geography')
    extended=host.snapshot()['round']['extended_code']
    parent=QWidget();engine=StubEngine();parent.engine=engine
    show_live_games(parent);dialog=parent._live_dialog
    monkeypatch.setattr(QInputDialog,'getText',lambda *a,**k:(extended,True))
    seen=[]
    def choose(parent,short,prompt):
        seen.append((short,prompt));return 'A'
    monkeypatch.setattr(live_geo_client,'show_live_geo_choices',choose)
    send=next(b for b in dialog.findChildren(QPushButton) if b.text()=='Submit answer / vote')
    send.click()
    assert seen==[(extended[:4],host.snapshot()['round']['question'])]
    assert engine.sent==[(extended,'A')]
    dialog.close();parent.close();host.close()


def test_read_only_feed_join_uses_extended_code_without_automatic_transmit(monkeypatch):
    from radio_arcade import live_choice_client,live_feed_client
    app=QApplication.instance() or QApplication([])
    class Follower:
        def current(self):return dict(active=True,round_code='2ABC',
            extended_code='2ABC-4000',title='Minority Rules',
            prompt='Choose the least popular option!',options=['Diamond','Moon','Star','Lightning'])
        def close(self):pass
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_URL','http://127.0.0.1:8767')
    monkeypatch.setattr(live_feed_client,'follower_from_env',lambda:Follower())
    parent=QWidget();engine=StubEngine();parent.engine=engine
    show_live_games(parent)
    dialog=parent._live_dialog
    join=next(b for b in dialog.findChildren(QPushButton) if b.text()=='Join current show')
    assert join.isEnabled()
    assert engine.sent==[]
    seen=[]
    def choose(parent,code,challenge):
        seen.append(code)
        assert engine.sent==[]
        return 'C'
    monkeypatch.setattr(live_choice_client,'ask_live_choice',choose)
    join.click()
    assert seen==['2ABC-4000']
    assert engine.sent==[('2ABC-4000','C')]
    dialog.close();parent.close()


def test_live_controls_use_dark_palette_and_public_pin(monkeypatch):
    from PySide6.QtWidgets import QApplication,QLabel
    app=QApplication.instance() or QApplication([])
    monkeypatch.setenv('RADIO_ARCADE_LIVE_NETBIRD_PIN','246810')
    parent=QWidget();engine=StubEngine();parent.engine=engine
    show_live_games(parent)
    dialog=parent._live_dialog
    css=dialog.styleSheet()
    assert 'QDialog { background-color:#081B2B' in css
    assert 'QTextBrowser { background:#10273A' in css
    assert any('WEB VIEWER PIN  246810' in label.text() for label in dialog.findChildren(QLabel))
    dialog.close();parent.close()
