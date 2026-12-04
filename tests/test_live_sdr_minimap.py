"""Minimal world inset uses real SDR coordinates; no graticule/guessing."""
import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage,QPainter
from PySide6.QtWidgets import QApplication
from radio_arcade.live_sdr_minimap import background_map,paint_sdr_minimap
from radio_arcade.live_geo_map import point_xy
from radio_arcade.live_broadcast import presentation_model, BroadcastCanvas


def render(lat,lon):
    app=QApplication.instance() or QApplication([])
    image=QImage(216,112,QImage.Format.Format_RGB32)
    image.fill('#07121F')
    p=QPainter(image)
    found=paint_sdr_minimap(p,QRectF(5,5,200,90),lat,lon,seconds=0.0)
    p.end()
    return image,found


def test_same_atlas_without_grid_has_a_red_dot_only_for_current_sdr():
    rect=QRectF(5,5,200,90)
    image,found=render(52.5,13.4)
    assert found
    point=point_xy(52.5,13.4,rect)
    marker=image.pixelColor(round(point.x()),round(point.y()))
    assert marker.red()>marker.green()*1.4
    assert marker.red()>marker.blue()*1.2
    other,found=render(45.55,-122.6)
    assert found
    pt2=point_xy(45.55,-122.6,rect)
    new_marker=other.pixelColor(round(pt2.x()),round(pt2.y()))
    assert new_marker.red()>new_marker.green()*1.4
    assert (round(point.x()),round(point.y()))!=(round(pt2.x()),round(pt2.y()))
    unknown,found=render(None,None)
    assert not found
    absent=unknown.pixelColor(round(point.x()),round(point.y()))
    assert absent.red()<marker.red()
    # Bad values are not silently drawn at Null Island or clamped.
    for lat,lon in ((float('nan'),13.4),(91,0),(0,181),('hello',12),(None,1)):
        _,found=render(lat,lon)
        assert not found
    # The static background is cached; same geographic polygons as live geo.
    assert background_map(200,90) is background_map(200,90)


def test_broadcast_receives_current_coordinates_not_next_sdr_coordinates():
    data={'active':False,'round':None,'game':[],'all_time':[],'achievements':[]}
    receiver={'state':'kiwi_requested','receiver':'Berlin Kiwi',
              'lat':52.5,'lon':13.4,'country':'Germany','grid':'JO62',
              'jump_at':10**10,'next_receiver':'Portland Kiwi',
              'next_country':'United States','next_grid':'CN85'}
    model=presentation_model(data,receiver,now=1000)
    assert (model['receiver_lat'],model['receiver_lon'])==(52.5,13.4)
    assert (model['receiver_country'],model['receiver_grid'])==('Germany','JO62')
    assert model['switch']['country']=='United States'
    assert model['switch']['grid']=='CN85'
    assert 'lat' not in model['switch'] and 'lon' not in model['switch']
    app=QApplication.instance() or QApplication([])
    view=BroadcastCanvas(lambda:data,lambda:receiver,demo=True)
    view.resize(960,540);view.show();app.processEvents()
    image=QImage(960,540,QImage.Format.Format_RGB32)
    view.render(image)
    assert not hasattr(view,'_last_draw_error'),getattr(view,'_last_draw_error',None)
    view.close()
