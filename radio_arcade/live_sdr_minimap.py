"""Compact, graticule-free world map inset for the active stream SDR.

Uses the *same bundled schematic land polygons* as the Globus geography map,
just with a darker palette and a single receiver-location dot. This is only
presentation: local receiver metadata supplies GPS; RF packets never do.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QLinearGradient, QPainter, QPainterPath,
                            QPen, QPixmap, QPolygonF, QRadialGradient)

from .games.world_geo import region_polygon_parts
from .live_dx import valid_position
from .live_geo_map import point_xy


@lru_cache(maxsize=8)
def background_map(width: int, height: int) -> QPixmap:
    """Render and cache static coastline geometry once per inset size."""
    canvas=QPixmap(width,height)
    canvas.fill(Qt.GlobalColor.transparent)
    p=QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing,True)
    r=QRectF(0,0,width,height)
    shape=QPainterPath()
    shape.addRoundedRect(r.adjusted(.5,.5,-.5,-.5),10,10)
    p.setClipPath(shape)
    ocean=QLinearGradient(r.topLeft(),r.bottomRight())
    ocean.setColorAt(0,QColor('#071C2A'))
    ocean.setColorAt(.65,QColor('#091B29'))
    ocean.setColorAt(1,QColor('#081521'))
    p.fillRect(r,QBrush(ocean))
    p.setPen(QPen(QColor('#29525A'),.48))
    p.setBrush(QColor('#183B46'))
    for territory in region_polygon_parts():
        for ring in territory:
            points=[point_xy(lat,lon,r) for lon,lat in ring]
            if len(points)>=3:
                p.drawPolygon(QPolygonF(points))
    # No graticule, no A-D pins, no political labels. Just the landmass.
    p.setClipping(False)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor('#32516B'),1.1))
    p.drawRoundedRect(r.adjusted(.7,.7,-.7,-.7),10,10)
    p.end()
    return canvas


def paint_sdr_minimap(p, rect, lat=None, lon=None, *, seconds=0.0):
    """Paint subtle map and moving red receiver marker; return marker validity."""
    # An offset soft shadow makes the inset look set into the glass surface.
    p.save()
    shadow=QColor('#000814');shadow.setAlpha(120)
    p.setPen(Qt.PenStyle.NoPen);p.setBrush(shadow)
    p.drawRoundedRect(rect.translated(0,3),11,11)
    width=max(1,round(rect.width()));height=max(1,round(rect.height()))
    p.drawPixmap(round(rect.x()),round(rect.y()),background_map(width,height))
    coords=valid_position(lat,lon)
    if coords is None:
        # An unknown SDR site is explicitly unknown, never mapped to 0,0.
        p.setPen(QColor('#88A9B5'))
        from PySide6.QtGui import QFont
        font=QFont('DejaVu Sans',10);font.setBold(True)
        p.setFont(font)
        p.drawText(rect,Qt.AlignmentFlag.AlignCenter,'LOCATION UNKNOWN')
        p.restore()
        return False
    point=point_xy(*coords,rect)
    # Restrained halo; very small periodic pulse to show an active site.
    pulse=.5+.5*math.sin(seconds*2.8)
    radius=11+3*pulse
    halo=QRadialGradient(point,radius)
    halo.setColorAt(0,QColor(255,93,94,165))
    halo.setColorAt(.35,QColor(255,76,82,83))
    halo.setColorAt(1,QColor(255,76,82,0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(halo))
    p.drawEllipse(point,radius,radius)
    p.setPen(QPen(QColor('#FFE1DF'),1.4))
    p.setBrush(QColor('#FF514D'))
    p.drawEllipse(point,4.7,4.7)
    p.restore()
    return True
