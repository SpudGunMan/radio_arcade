import pytest
pytest.importorskip('PySide6')
from radio_arcade.live_sounds import CueEvents,pcm,NOTES

def test_cues_are_event_driven_not_paint_driven():
    e=CueEvents()
    s=dict(active=True,round=dict(code='1ABC',entries=[dict(callsign='N0AAA')]))
    assert e.update(s) is None
    assert e.update(s) is None
    s['round']['entries'].append(dict(callsign='N0BBB'))
    assert e.update(s)=='received'
    assert e.update(s) is None
    s['round']['revealed']=True
    assert e.update(s)=='reveal'
    assert e.update(s) is None
    s['round']=dict(code='2ABC',entries=[])
    assert e.update(s)=='round'
    assert e.update(s) is None

def test_sounds_are_short_and_nonempty():
    for name in NOTES:
        data=pcm(name)
        assert 0<len(data)<96000
        assert any(data)
