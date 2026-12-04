"""Check the standalone host dialog's real Qt controls and event lifecycle."""
import pytest
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication, QWidget, QPushButton, QDialog

from radio_arcade.live_host_ui import LiveHostSetupDialog
from radio_arcade.live_desktop import show_live_games
from radio_arcade.live_games import LiveGames
from radio_arcade.live_presets import PRESETS


def test_local_regional_global_switch_changes_all_three_fields():
    app=QApplication.instance() or QApplication([])
    form=LiveHostSetupDialog()
    assert form.preset.currentData()=='regional'
    for key,preset in PRESETS.items():
        form.preset.setCurrentIndex(form.preset.findData(key))
        values=form.config()
        assert (values['minutes'],values['vote_minutes'],values['reveal_seconds'])==(
            preset.round_minutes,preset.vote_minutes,preset.reveal_seconds)
        assert values['duration_minutes'] is None
        assert values['mode']=='party'
        assert values['preset']==key
        assert preset.label in form.preset.currentText()
    form.preset.setCurrentIndex(form.preset.findData('global'))
    assert '24 hours' in form.description.text()
    form.round.setValue(90)
    form.vote.setValue(40)
    form.reveal.setValue(45)
    form.duration.setValue(180)
    form.bands.setText(' 40m , 20m, 2m, 20m')
    cfg=form.config()
    assert (cfg['minutes'],cfg['vote_minutes'],cfg['reveal_seconds'])==(90,40,45)
    assert cfg['duration_minutes']==180
    assert cfg['bands']==['40m','20m','2m','20m']
    form.close()


class HostEngine:
    tx_enabled=True
    observer_mode=False
    callsign='K7ABC'
    def __init__(self,path):self.live_games=LiveGames(path)


def test_desktop_host_button_starts_chosen_preset_without_rf(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    parent=QWidget();engine=HostEngine(tmp_path/'host.db');parent.engine=engine
    show_live_games(parent)
    dialog=parent._live_dialog
    seen=[]
    def submit_setup(self):
        self.preset.setCurrentIndex(self.preset.findData('global'))
        self.game.setCurrentIndex(self.game.findData('geography'))
        self.bands.setText('20m,40m')
        seen.append(self.config())
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(LiveHostSetupDialog,'exec',submit_setup)
    btn=next(b for b in dialog.findChildren(QPushButton) if b.text()=='Host event')
    btn.click()
    assert len(seen)==1
    snap=engine.live_games.snapshot()
    assert snap['timing']['preset']=='global'
    assert snap['round']['game_key']=='geography'
    assert snap['bands']==['20m','40m']
    assert snap['round']['deadline']-engine.live_games.clock()>86390
    # Canceling an already-open event setup cannot mutate host state.
    engine.live_games.end()
    previous=engine.live_games.snapshot()['round']['code']
    monkeypatch.setattr(LiveHostSetupDialog,'exec',lambda self:QDialog.DialogCode.Rejected)
    btn.setEnabled(True);btn.click()
    assert engine.live_games.snapshot()['round']['code']==previous
    dialog.close();parent.close();engine.live_games.close()
