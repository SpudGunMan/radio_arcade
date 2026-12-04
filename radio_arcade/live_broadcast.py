"""Radio Arcade LIVE 16:9 broadcast board, independent of on-air transport.

Run: python -m radio_arcade.live_broadcast [--db PATH] [--status-file PATH]
For previews: python -m radio_arcade.live_broadcast --demo --windowed
This view never sends RF or changes the receiver. It reads local host state.
"""
from __future__ import annotations
import argparse
import math
import os
import random
import time
from pathlib import Path
from PySide6.QtCore import Qt, QRectF, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QRadialGradient, QPainter, QPainterPath, QPen, QBrush
from PySide6.QtWidgets import QApplication, QWidget
from .live_presentation import countdown, VoteMotion, AchievementFeed, ReceptionCelebration, RevealCelebration
from .live_receivers import next_switch, read_status, sdr_grid
from .live_geo_map import paint_geo_map
from .live_sdr_minimap import paint_sdr_minimap

BG="#07121F"; SURFACE="#102437"; PANEL="#152C42"; STROKE="#315066"
INK="#EFF9FE"; MUTED="#92B1C7"; MINT="#46E7B6"; GOLD="#FFCB67"
BLUE="#55B9FF"; PINK="#FF81AD"; PURPLE="#BDA5FF"
ACCENTS=[MINT, BLUE, GOLD, PINK]
from .live_pin import NETBIRD_PIN_ENV, configured_netbird_pin


def presentation_model(data,receiver=None,now=None):
    """Pure presentation model. The receiver countdown is never guessed."""
    now=time.time() if now is None else now
    r=data.get('round') or {}
    label,remaining=countdown(data,now)
    rx=receiver or {}
    switch=next_switch(rx,now)
    voting=bool(r.get('voting'))
    ballot=data.get('ballot') if voting else None
    counts=(ballot or {}).get('counts',[])
    leaders=(ballot or {}).get('leaders',[])
    if r.get('revealed'):leaders=r.get('winners',[])
    return dict(phase=data.get('phase') or 'ready', label=label, timer=remaining,
        code=r.get('code'), extended_code=r.get('extended_code'), geo=r.get('geo'), dx=r.get('dx'), title=r.get('title') or 'The party is getting started',
        prompt=r.get('question') or 'Waiting for the next game', choices=r.get('choices',[]),
        voting=voting, revealed=r.get('revealed',False), counts=counts,
        leaders=leaders, total=sum(counts),
        scores=data.get('game',[]), all_time=data.get('all_time',[]),
        last_result=data.get('last_result'),
        achievements=data.get('achievements',[]), submissions=len(r.get('entries',[])),
        participants=[x['callsign'] for x in r.get('entries',[]) if x.get('callsign')],
        receiver=rx.get('receiver') or 'Receiver not reported',
        receiver_country=rx.get('country'),receiver_grid=rx.get('grid'),
        receiver_lat=rx.get('lat'),receiver_lon=rx.get('lon'),
        band=rx.get('band') or data.get('band'),
        switch=switch, rx_state=rx.get('state') or 'idle',
        mode=data.get('mode') or 'standby', pace=(data.get('timing') or {}).get('preset'))



def vote_tally_label(count,total):
    """Compact figures, keeping the status badge and tally separate."""
    def compact(number):
        if number >= 999_500_000:
            return f'{number/1_000_000_000:.0f}B'
        if number >= 999_500:
            return f'{number/1_000_000:.0f}M' if number >= 10_000_000 else f'{number/1_000_000:.1f}M'
        if number >= 10_000:
            return f'{number/1_000:.0f}K'
        return str(number)
    percent=100*count/total if total else 0
    return f'{compact(count)} / {percent:.0f}%'

class BroadcastCanvas(QWidget):
    """Screen-only display: no transport, controllers, or game mutations."""
    def __init__(self,snapshot,receiver=None,*,demo=False,parent=None):
        super().__init__(parent)
        self.snapshot=snapshot
        self.receiver=receiver or (lambda:{})
        self.demo=demo
        self.netbird_pin=configured_netbird_pin()
        self.motion=VoteMotion()
        self.feed=AchievementFeed()
        self.receptions=ReceptionCelebration()
        self.reveals=RevealCelebration()
        self.phase_key=None
        self.phase_time=time.monotonic()
        self.last_scores=[]
        self.scores_start=time.monotonic()
        self.setWindowTitle('Radio Arcade LIVE — Broadcast' + (' [DEMO]' if demo else ''))
        self.setMinimumSize(960,540)
        self.resize(1440,810)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.timer=QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.update)
        self.timer.start()

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape:
            self.close()
        elif event.key()==Qt.Key.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        else:super().keyPressEvent(event)

    @staticmethod
    def col(value):return QColor(value)

    def box(self,p,x,y,w,h,bg,stroke=None,r=18,sw=1):
        p.setPen(QPen(QColor(stroke),sw) if stroke else Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(bg)))
        p.drawRoundedRect(QRectF(x,y,w,h),r,r)

    def text(self,p,x,y,words,size=24,color=INK,weight=False,max_width=None,align=None):
        font=QFont('DejaVu Sans',int(size));font.setBold(weight)
        p.setFont(font);p.setPen(QColor(color))
        value=str(words)
        if max_width:
            value=QFontMetrics(font).elidedText(value,Qt.TextElideMode.ElideRight,int(max_width))
        metrics=QFontMetrics(font)
        # y refers to top, not baseline.
        if align=='right':x-=metrics.horizontalAdvance(value)
        p.drawText(int(x),int(y+metrics.ascent()),value)
        return metrics.height()

    @staticmethod
    def _wrap_text(value, metrics, width):
        """Wrap on measured glyph widths; handle long URLs/tokens too."""
        result=[]
        for paragraph in str(value).split('\n'):
            if not paragraph:
                result.append('');continue
            line=''
            for word in paragraph.split():
                candidate=f'{line} {word}' if line else word
                if metrics.horizontalAdvance(candidate)<=width:
                    line=candidate
                    continue
                if line:
                    result.append(line)
                    line=''
                # No whitespace inside a long token: break it at the glyph.
                for letter in word:
                    if line and metrics.horizontalAdvance(line+letter)>width:
                        result.append(line)
                        line=''
                    line+=letter
            if line:result.append(line)
        return result or ['']

    @classmethod
    def fitted_lines(cls,value,width,height,*,size=24,min_size=13,max_lines=3,bold=True):
        """Fit readable multi-line text in a fixed broadcast region.

        Shrink only as necessary. Last-resort ellipsis applies solely to
        pathological amounts of text, never to an ordinary second line.
        """
        for point_size in range(size,min_size-1,-1):
            font=QFont('DejaVu Sans',point_size)
            font.setBold(bold)
            metrics=QFontMetrics(font)
            lines=cls._wrap_text(value,metrics,width)
            line_height=metrics.height()
            if len(lines)<=max_lines and len(lines)*line_height<=height:
                return point_size,lines,line_height
        font=QFont('DejaVu Sans',min_size);font.setBold(bold)
        metrics=QFontMetrics(font)
        lines=cls._wrap_text(value,metrics,width)
        last=metrics.elidedText(' '.join(lines[max_lines-1:]),Qt.TextElideMode.ElideRight,int(width))
        return min_size,lines[:max_lines-1]+[last],metrics.height()

    def wrapped(self,p,x,y,value,width,height,*,size=24,min_size=13,max_lines=3,color=INK,bold=True):
        font_size,lines,line_height=self.fitted_lines(value,width,height,size=size,
                        min_size=min_size,max_lines=max_lines,bold=bold)
        for i,line in enumerate(lines):
            self.text(p,x,y+i*line_height,line,font_size,color,bold)
        return len(lines)*line_height

    def paintEvent(self,_event):
        try:
            data=self.snapshot()
            receiver=self.receiver()
            if not isinstance(data,dict):data={}
            if not isinstance(receiver,dict):receiver={}
            now=time.time()
            display=presentation_model(data,receiver,now)
            key=(display['phase'],display['code'])
            if key!=self.phase_key:
                self.phase_key=key;self.phase_time=time.monotonic()
            self.motion.update(data)
            notice=self.feed.update(data)
            reception=self.receptions.update(data)
            reveal=self.reveals.update(data)
            painter=QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing,True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing,True)
            painter.fillRect(self.rect(),QColor(BG))
            # Preserve 16:9 composition if a client resizes the window.
            scale=min(self.width()/1920,self.height()/1080)
            painter.translate((self.width()-1920*scale)/2,(self.height()-1080*scale)/2)
            painter.scale(scale,scale)
            self.draw_board(painter,display,notice)
            if reveal and (display['code']==reveal['code'] or display['revealed']):self.draw_reveal(painter,reveal)
            elif reveal:self.draw_reveal(painter,reveal,compact=True)
            elif reception:self.draw_reception(painter,reception)
            painter.end()
        except Exception as exc:
            # Keep rendering alive after a transient SQLite/receiver-status error.
            p=QPainter(self)
            p.fillRect(self.rect(),QColor(BG))
            p.setPen(QColor(GOLD));p.drawText(20,40,'Broadcast state temporarily unavailable')
            p.end()
            self._last_draw_error=str(exc)

    def glass(self,p,x,y,w,h,*,accent=None,glow=False,r=23,fill='#10253A'):
        """Consistent dark-glass card with subtle shadow, rim and top sheen."""
        if glow and accent:
            for n in (13,8,4):
                c=QColor(accent);c.setAlpha(10 if n==13 else 15 if n==8 else 20)
                p.setPen(Qt.PenStyle.NoPen);p.setBrush(c)
                p.drawRoundedRect(QRectF(x-n/2,y-n/2,w+n,h+n),r+n/3,r+n/3)
        shadow=QColor('#01070C');shadow.setAlpha(90)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(shadow)
        p.drawRoundedRect(QRectF(x+1,y+7,w,h),r,r)
        g=QLinearGradient(x,y,x+w*.45,y+h)
        g.setColorAt(0,QColor(fill))
        g.setColorAt(.54,QColor('#11273C'))
        g.setColorAt(1,QColor('#0C2032'))
        p.setBrush(QBrush(g))
        rim=QColor(accent if accent else '#36536A')
        rim.setAlpha(145 if accent else 175)
        p.setPen(QPen(rim,1.3))
        p.drawRoundedRect(QRectF(x,y,w,h),r,r)
        sheen=QLinearGradient(x,y,x,y+57)
        sheen.setColorAt(0,QColor(255,255,255,17))
        sheen.setColorAt(1,QColor(255,255,255,0))
        path=QPainterPath();path.addRoundedRect(QRectF(x+2,y+2,w-4,h-4),r-1,r-1)
        p.save();p.setClipPath(path);p.fillRect(QRectF(x+2,y+2,w-4,57),QBrush(sheen));p.restore()

    def pill(self,p,x,y,label,*,accent=MINT,fill='#153E3D',w=None,h=31,size=15):
        font=QFont('DejaVu Sans',int(size));font.setBold(True)
        metrics=QFontMetrics(font)
        if w is None:w=metrics.horizontalAdvance(str(label))+32
        self.box(p,x,y,w,h,fill,None,h/2)
        self.text(p,x+16,y+(h-metrics.height())/2,label,size,accent,True,
                  max_width=w-30)
        return w

    def fitted_text(self,p,x,y,value,width,*,size=64,min_size=18,color=INK,bold=True):
        """Single-line type scaled to fit, never paint beyond the assigned card."""
        for pt in range(size,min_size-1,-1):
            font=QFont('DejaVu Sans',pt);font.setBold(bold)
            if QFontMetrics(font).horizontalAdvance(str(value))<=width:
                return self.text(p,x,y,value,pt,color,bold)
        return self.text(p,x,y,value,min_size,color,bold,max_width=width)

    def atmosphere(self,p):
        bg=QLinearGradient(0,0,1920,1080)
        bg.setColorAt(0,QColor('#071520'))
        bg.setColorAt(.55,QColor('#071A29'))
        bg.setColorAt(1,QColor('#11172C'))
        p.fillRect(QRectF(0,0,1920,1080),QBrush(bg))
        for cx,cy,r,color in ((1060,95,620,'#236E89'),(150,850,520,'#0B7568'),
                               (1840,700,550,'#463C8A')):
            glow=QRadialGradient(cx,cy,r)
            a=QColor(color);a.setAlpha(65)
            glow.setColorAt(0,a);a.setAlpha(0);glow.setColorAt(1,a)
            p.setBrush(QBrush(glow));p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(cx-r,cy-r,r*2,r*2))
        p.setPen(QPen(QColor(83,132,166,20),1))
        for x in range(0,1921,80):p.drawLine(x,0,x,1080)
        for y in range(0,1081,80):p.drawLine(0,y,1920,y)
        # Stable pinprick highlights; no random shimmer/flicker.
        for x,y in ((680,40),(1224,70),(1750,157),(132,880),(1300,885)):
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(105,229,221,105))
            p.drawEllipse(QRectF(x,y,3,3))

    def draw_board(self,p,d,notice):
        self.atmosphere(p)
        phase=d['phase']
        is_vote=d['voting']
        now=time.monotonic()
        left,mid,right=40,762,1312
        # Branding/nav: purposefully sparse so it reads at 720p.
        self.glass(p,40,28,1840,112,r=24)
        self.box(p,63,48,67,68,'#174B55',MINT,17)
        p.setPen(QPen(QColor(MINT),3));p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(79,65,35,24),5,5)
        p.drawLine(87,77,97,77);p.drawLine(92,72,92,82)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(GOLD))
        p.drawEllipse(QRectF(109,71,5,5));p.drawEllipse(QRectF(114,78,5,5))
        self.text(p,149,46,'RADIO ARCADE',36,INK,True)
        self.pill(p,585,58,'LIVE',accent=BG,fill=MINT,w=90,size=17)
        self.text(p,149,93,'THE ON-AIR GAME SHOW',16,MUTED,True)
        self.fitted_text(p,1065,50,d['title'].upper(),545,size=20,min_size=14,color=MUTED)
        from .live_presets import PRESETS
        pace=d.get('pace')
        pace_label=PRESETS[pace].label.upper() if pace in PRESETS else 'CUSTOM TIMING'
        self.fitted_text(p,1065,87,d['mode'].upper()+'  /  '+pace_label,535,
                         size=17,min_size=14,color=MINT)
        self.pill(p,1656,61,'SIMULATION' if self.demo else 'LIVE BOARD',
                  accent=GOLD,fill='#4B3B25',w=195,size=13)
        # Optional public-viewer NetBird proxy PIN. Intentionally distinct
        # from the game's 4/8-hex code and the clients' private header token.
        if self.netbird_pin:
            # Full-width readable viewer badge: no clipping in a narrow pill.
            # Reserve the upper-right band, leaving title and code separate.
            badge=('DEMO WEB PIN  ' if self.demo else 'WEB VIEWER PIN  ')+self.netbird_pin
            font=QFont('DejaVu Sans',18);font.setBold(True)
            required=QFontMetrics(font).horizontalAdvance(badge)+42
            width=min(420,max(245,required))
            self.box(p,1880-width,115,width,39,'#493627','#D7A950',11,1)
            self.text(p,1900-width,120,badge,18,GOLD,True,max_width=width-32)

        # Two separate, non-overlapping hero cards. Code never shares timer
        # typography region; their coordinates are deliberately disjoint.
        timer_accent=PINK if (self._seconds(d['timer']) is not None and
            self._seconds(d['timer'])<=10 and phase in ('voting','accepting','reveal')) else GOLD
        self.glass(p,40,161,700,245,accent=timer_accent,glow=timer_accent==PINK)
        self.text(p,78,184,d['label'].upper(),22,MINT,True)
        self.fitted_text(p,72,225,d['timer'],624,size=84,min_size=58,
                         color=timer_accent,bold=True)
        # Fine progress accent at the base, visual indicator, not a fabricated
        # percentage or time since start.
        p.setPen(QPen(QColor('#42647B'),1))
        p.drawLine(79,357,696,357)
        self.text(p,78,371,'ROUND CLOCK',17,MUTED,True)
        p.setPen(Qt.PenStyle.NoPen)
        for j in range(10):
            c=QColor(timer_accent if j==int(now*1.2)%10 else '#284D60')
            p.setBrush(c);p.drawRoundedRect(QRectF(485+j*19,380,13,5),2,2)

        self.glass(p,762,161,528,245,accent=BLUE,glow=True)
        self.text(p,796,183,'YOUR GAME CODE',21,BLUE,True)
        code=d['code'] or '----'
        self.fitted_text(p,796,218,code,345,size=70,min_size=50,color=INK)
        signals=d['total'] if is_vote else d['submissions']
        self.pill(p,1166,246,str(signals)+' RX',accent=MINT,fill='#1A4B43',w=92,size=15)
        if d.get('extended_code'):
            self.fitted_text(p,798,311,'EXTENDED  '+d['extended_code'],442,
                             size=17,min_size=13,color=MUTED)
        p.setPen(QPen(QColor('#3B647B'),1))
        p.drawLine(795,339,1253,339)
        tag=('DX CHECK-IN  /  LONGEST RECEPTION' if d.get('dx') else
             'VOTE  /  '+('NEXT GAME' if code.startswith('3') else 'NEXT BAND') if is_vote
             else 'PLAY  /  '+d['title'].upper())
        self.fitted_text(p,797,346,tag,455,size=18,min_size=14,color=MINT)
        self.fitted_text(p,797,377,'RADIO ARCADE  ›  LIVE GAMES  ›  A–D',448,
                         size=17,min_size=13,color=MUTED)

        # Top-right scoreboard with coherent row spacing and warm leader glow.
        self.glass(p,1312,161,568,715,accent=None)
        self.text(p,1350,189,'LEADERBOARD',28,INK,True)
        self.pill(p,1746,185,'TOP 5',accent=GOLD,fill='#463A2B',w=93,size=14)
        p.setPen(QPen(QColor('#36566A'),1));p.drawLine(1350,238,1843,238)
        scores=d['scores'][:5]
        if scores:
            key=tuple((x.get('callsign'),x.get('points')) for x in scores)
            if key!=tuple(self.last_scores):
                self.last_scores=list(key);self.scores_start=now
            for i,row in enumerate(scores):
                y=251+i*53
                leader=i==0
                pulse=max(0,1-(now-self.scores_start)/2) if leader else 0
                self.glass(p,1350,y,494,48,accent=GOLD if leader else None,
                           glow=bool(leader and pulse>.1),r=13,fill='#1E3749' if leader else '#162C3F')
                self.box(p,1364,y+7,39,34,'#4C3A29' if leader else '#1B3B4D',None,10)
                self.text(p,1372,y+10,f'{i+1:02d}',18,GOLD if leader else MUTED,True)
                self.text(p,1417,y+10,row.get('callsign','?'),20,INK,True,max_width=265)
                self.text(p,1814,y+10,str(row.get('points',0)),21,MINT,True,align='right')
        else:
            self.text(p,1380,299,'The leaderboard awaits',23,INK,True)
            self.wrapped(p,1380,346,'Get on the board with your first correct answer.',
                         425,95,size=21,max_lines=3,color=MUTED,bold=False)
            self.box(p,1380,464,415,8,'#244257',None,4)
            self.box(p,1380,494,340,8,'#1B3649',None,4)

        # The most recently revealed game answer stays visible throughout the
        # next question AND both game/band voting intermissions. It never
        # includes answers to the current still-open game.
        previous=d.get('last_result')
        self.glass(p,1349,526,496,161,accent=BLUE if previous else None,
                   r=16,fill='#122F41')
        self.text(p,1370,537,'PREVIOUS ANSWER',17,MINT if previous else MUTED,True)
        if previous:
            self.pill(p,1745,534,previous['code'],accent=GOLD,fill='#453A2B',w=84,h=27,size=13)
            self.wrapped(p,1370,567,previous.get('question',''),449,56,
                         size=17,min_size=12,max_lines=3,color=INK,bold=False)
            self.wrapped(p,1370,631,previous.get('answer',''),450,47,
                         size=20,min_size=13,max_lines=2,color=GOLD,bold=True)
        else:
            self.text(p,1370,582,'No completed questions yet',19,MUTED)
        # Current-round roster is independent of score and correctness.
        participants=d.get('participants',[])
        heading='CHECKED IN' if d.get('dx') else 'VOTED' if is_vote else 'ANSWERED'
        self.text(p,1350,698,heading+' THIS ROUND',18,MINT,True)
        self.pill(p,1763,692,str(len(participants)),accent=MINT,fill='#164940',w=82,h=31,size=15)
        if participants:
            # Page in chronological groups; keep the newest group visible first.
            page_size=12
            pages=(len(participants)+page_size-1)//page_size
            page=(pages-1-int(now/5)%pages)
            visible=participants[page*page_size:(page+1)*page_size]
            for i,call in enumerate(visible):
                x=1350+(i%3)*166;y=735+(i//3)*28
                self.box(p,x,y,158,25,'#183C46',None,7)
                self.fitted_text(p,x+8,y+2,call,142,size=14,min_size=10,color=INK)
            if pages>1:self.text(p,1745,702,f'{page+1}/{pages}',12,MUTED,align='right')
        else:
            self.text(p,1350,746,'Waiting for the first signal…',20,MUTED,True)
        if notice and notice.get('title') not in ('Answer received','Check-in heard'):
            self.fitted_text(p,1350,851,notice.get('callsign','')+' · '+notice.get('title',''),490,
                             size=13,min_size=10,color=GOLD)

        # Game question/voting section: dynamic choice heights use available
        # space rather than leave the two-choice ballot mostly empty.
        self.glass(p,40,426,1250,450)
        self.pill(p,76,448,'LIVE VOTE' if is_vote else 'QUESTION',
                  accent=BG,fill=PURPLE if is_vote else BLUE,w=154,size=14)
        self.text(p,251,451,d['title'].upper(),20,MUTED,True,max_width=995)
        self.wrapped(p,76,492,d['prompt'],1159,96,size=30,min_size=18,
                     max_lines=3,color=INK,bold=True)
        p.setPen(QPen(QColor('#305266'),1));p.drawLine(77,595,1253,595)
        options=d['choices'][:4]
        if d.get('dx'):
            dx=d['dx']
            leaders=dx.get('leaders',[])
            if leaders:
                top=leaders[0]
                self.glass(p,78,608,514,225,accent=GOLD,glow=True,r=18,fill='#25394B')
                self.text(p,106,628,'LONGEST SDR-OBSERVED PATH',17,GOLD,True)
                self.fitted_text(p,106,662,f"{top['km']:,.0f} KM",465,size=57,min_size=34,color=INK)
                self.text(p,107,729,top['callsign'],26,MINT,True,max_width=440)
                self.wrapped(p,107,771,'Heard via '+top['receiver'],454,49,
                             size=16,min_size=12,max_lines=2,color=MUTED,bold=False)
                self.text(p,617,621,'DX LEADERBOARD',19,MINT,True)
                for i,entry in enumerate(leaders[:4]):
                    y=654+i*46
                    self.box(p,607,y,635,42,'#193D49' if i==0 else '#162E43',None,10)
                    self.text(p,627,y+7,str(i+1)+'.  '+entry['callsign'],17,GOLD if i==0 else INK,True,max_width=360)
                    self.text(p,1223,y+7,f"{entry['km']:,.0f} km",18,MINT,True,align='right')
            else:
                self.text(p,103,650,'WAITING FOR THE FIRST DX CHECK-IN',26,GOLD,True)
                self.wrapped(p,104,704,'Enter the 6xxx code in Radio Arcade Live. Opt in to transmit an approximate four-character Maidenhead grid.',
                             1070,105,size=22,min_size=16,max_lines=3,color=INK,bold=False)
            self.text(p,85,848,f"{dx['checked_in']} CHECKED IN  /  {dx['located']} WITH SDR COORDINATES  /  GRIDS SELF-REPORTED",
                      14,MUTED,True,max_width=1139)
        elif d.get('geo'):
            geo=d['geo']
            paint_geo_map(p,QRectF(79,607,1170,242),geo['markers'],
                          reveal=geo.get('answer') if d['revealed'] else None)
            self.text(p,91,852,'CHOOSE THE MARKER  /  A · B · C · D',14,MUTED,True)
        elif not options:
            self.text(p,110,650,'NEXT ROUND STARTING SOON',31,MUTED,True)
        else:
            n=len(options)
            height=57 if n==4 else 74 if n==3 else 93 if n==2 else 129
            gap=8 if n>=3 else 13
            top=609
            # The lower right is a reserved 200px tally/status column.
            for i,choice in enumerate(options):
                y=top+i*(height+gap)
                leading=i in d['leaders']
                newvote=is_vote and self.motion.pulse(i)
                accent=ACCENTS[i]
                highlight=MINT if leading else accent
                self.glass(p,76,y,1177,height,accent=highlight if leading else None,
                           glow=False,r=12,fill='#1B3247' if leading else '#142D40')
                bars=self.motion.values() if is_vote else []
                fraction=bars[i] if i<len(bars) else 0
                if is_vote and fraction>0:
                    filled=min(1165,max(2,1165*fraction))
                    p.save();p.setOpacity(.17)
                    self.box(p,82,y+4,filled,height-8,
                             MINT if leading else BLUE,None,9)
                    p.restore()
                    self.box(p,82,y+height-11,filled,7,
                             MINT if leading else BLUE,None,3)
                icon_y=y+(height-43)/2
                self.box(p,90,icon_y,43,43,highlight,None,12)
                self.text(p,101,icon_y+7,chr(65+i),21,BG,True)
                reserved=840 if is_vote else 1020
                self.wrapped(p,150,y+max(4,(height-51)/2),choice,reserved-150,
                             height-8,size=23 if n<=2 else 20,min_size=13,
                             max_lines=3 if n<=2 else 2,color=INK,bold=True)
                if is_vote:
                    count=d['counts'][i] if i<len(d['counts']) else 0
                    if leading or newvote:
                        self.pill(p,887,y+(height-30)/2,'LEADING' if leading else 'NEW VOTE',
                                  accent=MINT if leading else GOLD,
                                  fill='#164940' if leading else '#4A3C28',w=114,h=30,size=12)
                    self.text(p,1224,y+(height-29)/2,vote_tally_label(count,d['total']),
                              21,highlight,True,align='right')
                elif d['revealed'] and leading:
                    self.pill(p,1085,y+(height-32)/2,'WINNER',accent=MINT,
                              fill='#164940',w=130,h=32,size=15)
            if n<=2 and is_vote:
                self.text(p,85,837,'LIVE RESULTS  /  VOTES COUNTED ONCE PER CALLSIGN',
                          15,MUTED,True,max_width=1100)

        # Bottom radio information: receiver identity and a distinct upcoming
        # switch countdown, with no invented ETA when no schedule is reported.
        self.glass(p,40,898,1840,147,r=24)
        self.glass(p,57,914,673,114,r=16,fill='#142D41')
        self.text(p,77,927,'LISTENING VIA SDR',16,MUTED,True)
        self.fitted_text(p,77,953,d['receiver'],429,size=23,min_size=14,color=INK)
        current_meta='  ·  '.join((d.get('receiver_country') or 'Country not reported',
                                  'GRID '+(d.get('receiver_grid') or 'not reported')))
        self.fitted_text(p,77,987,current_meta,424,size=17,min_size=12,color=GOLD)
        self.text(p,77,1009,(d['band'] or 'BAND UNKNOWN')+'  /  '+d['rx_state'].replace('_',' ').upper(),
                  13,MINT,True,max_width=422)
        # Reuse the geography game's simplified landmass with no gridlines.
        # The dot is drawn ONLY from valid current-SDR coordinates supplied
        # by the receive-side director; the next site is a plan, not active.
        paint_sdr_minimap(p,QRectF(519,924,200,90),
                          d.get('receiver_lat'),d.get('receiver_lon'),
                          seconds=time.monotonic())
        self.glass(p,748,914,1114,114,r=16,fill='#142D41')
        self.text(p,774,927,'UP NEXT  /  SDR SWITCH',16,MUTED,True)
        switch=d['switch']
        if switch:
            self.fitted_text(p,774,952,switch['label'],290,size=50,min_size=34,
                             color=GOLD)
            self.fitted_text(p,1090,958,switch['next'],733,size=23,min_size=14,color=INK)
            next_meta='  ·  '.join((switch.get('country') or 'Country not reported',
                                  'GRID '+(switch.get('grid') or 'not reported')))
            self.fitted_text(p,1090,991,next_meta,731,size=17,min_size=12,color=GOLD)
            self.pill(p,1707,930,'PLANNED',accent=GOLD,fill='#443B27',w=123,h=27,size=12)
        else:
            self.text(p,774,970,'NO SWITCH SCHEDULE REPORTED',23,MUTED,True)
        # Subtle phase-transition underline, never obscures text.
        age=now-self.phase_time
        if age<1.3:
            p.setPen(QPen(QColor(MINT),3))
            p.drawLine(45,416,45+int(1240*min(1,age/1.3)),416)

    def draw_reveal(self,p,result,compact=False):
        """Celebrate points in the question area; keep the current code and clock visible."""
        awards,page,pages=self.reveals.page()
        if compact:
            # A new round may already be accepting answers; do not hide its question.
            self.box(p,40,898,1840,147,'#163E38',GOLD,24,2)
            self.fitted_text(p,76,910,'ROUND '+result['code']+' · '+result.get('answer',''),1750,size=23,min_size=14,color=GOLD)
            for i,row in enumerate(awards):
                x=76+(i%4)*445;y=953+(i//4)*41
                self.fitted_text(p,x,y,row['callsign']+'  +'+str(row['points'])+' PTS',425,size=19,min_size=13,color=MINT if row['points'] else MUTED)
            return
        self.glass(p,40,426,1250,450,accent=GOLD,glow=True,r=24,fill='#23443C')
        self.pill(p,76,448,'ROUND RESULTS',accent=BG,fill=GOLD,w=218,size=16)
        self.text(p,315,451,'ROUND '+result['code'],18,MUTED,True)
        self.wrapped(p,76,493,result.get('answer',''),1165,92,size=34,min_size=20,
                     max_lines=2,color=GOLD,bold=True)
        all_awards=result.get('awards',[])
        winners=sum(x['points']>0 for x in all_awards)
        self.text(p,76,595,f'{winners} SCORING OPERATORS  /  {sum(x["points"] for x in all_awards):,} POINTS AWARDED',19,MINT,True)
        if not awards:
            self.text(p,76,669,'No submissions scored this round',28,MUTED,True)
        for i,row in enumerate(awards):
            x=76+(i%2)*590;y=636+(i//2)*52
            points=row['points']
            self.box(p,x,y,570,46,'#184A43' if points else '#23374A',MINT if points else None,10)
            self.fitted_text(p,x+15,y+6,row['callsign'],340,size=23,min_size=14,color=INK)
            self.text(p,x+550,y+6,f'+{points:,} PTS',22,GOLD if points else MUTED,True,align='right')
        if pages>1:self.text(p,1250,595,f'PAGE {page}/{pages}',16,MUTED,True,align='right')

    def draw_reception(self,p,reception):
        """Big animated lower-third; question, clock and codes stay readable."""
        call, title, code=reception
        remaining=max(0,self.receptions.until-self.receptions.clock())
        age=4.5-remaining
        entrance=min(1,max(0,age/.35))
        exit_=min(1,remaining/.3)
        opacity=min(entrance,exit_)
        p.save();p.setOpacity(opacity)
        # Use the receiver-info strip temporarily, not the question or options.
        y=898+int((1-entrance)**3*140)
        self.box(p,40,y,1840,147,'#0B302F',MINT,24,3)
        self.box(p,60,y+17,112,112,'#46E7B6',None,24)
        self.text(p,79,y+30,'RX',44,BG,True)
        self.text(p,200,y+13,title+'  ·  YOU MADE IT ON AIR!',23,GOLD,True)
        self.fitted_text(p,200,y+47,call,1090,size=57,min_size=35,color=INK)
        self.pill(p,1520,y+48,'ROUND '+code,accent=MINT,fill='#164940',w=290,h=50,size=22)
        self.text(p,1290,y+105,'SIGNAL CONFIRMED',17,MINT,True)
        p.restore()

    @staticmethod
    def _seconds(value):
        try:
            pieces=[int(x) for x in value.split(':')]
            return sum(v*60**i for i,v in enumerate(reversed(pieces)))
        except (AttributeError,ValueError):return None


class DemoSource:
    """Explicit synthetic local display for preview; not attached to RF."""
    def __init__(self,game='trivia'):
        from .live_games import LiveGames
        self.base=time.time()
        self.start=time.monotonic()
        self.clock=lambda:self.base+(time.monotonic()-self.start)*2.0
        self.live=LiveGames(':memory:',self.clock)
        self.live.start(1,mode='party',game=game,bands=['40m','20m','2m'],vote_minutes=1,reveal_seconds=9)
        self.sent=set()
        self.receivers=['Pacific Northwest SDR','Berlin SDR','Mid-Atlantic SDR']
        self.positions=[(45.55,-122.6),(52.5,13.4),(39.1,-76.6)]
        self.countries=['United States','Germany','United States']
        self.step=0
    def snapshot(self):
        from .live_games import submission
        self.live.tick()
        r=self.live.snapshot()['round']
        if r and not r['revealed']:
            elapsed=max(0,self.clock()-(r['deadline']-60))
            target=min(6,int(elapsed//3))
            for i in range(target):
                key=(r['code'],i)
                if key not in self.sent:
                    source=['AG7SU','K7ABC','N0AAA','W7XYZ','VE7ABC','K6AAA'][i]
                    if r['game_key']=='dx_checkin':
                        from .live_dx import checkin_packet
                        grid=['CN85','EM10','FN31','IO91','DO30','PM95'][i]
                        packet=checkin_packet(source,r['code'],grid)
                    else:
                        answer='ABCD'[(i+int(r['code'][-1],16))%len(r['choices'])]
                        packet=submission(source,r['code'],answer)
                    loc=self.positions[i%3]
                    self.live.receive(packet,receiver=f'kiwi-{i%3}',band=['40m','20m','2m'][i%3],
                                      receiver_lat=loc[0],receiver_lon=loc[1])
                    self.sent.add(key)
        return self.live.snapshot()
    def receiver(self):
        elapsed=time.monotonic()-self.start
        i=int(elapsed//30)%3
        return {'state':'kiwi_requested','receiver':self.receivers[i],
                'band':['40m','20m','2m'][i], 'jump_at':time.time()+30-elapsed%30,
                'next_receiver':self.receivers[(i+1)%3],
                'lat':self.positions[i][0],'lon':self.positions[i][1],
                'country':self.countries[i],
                'next_country':self.countries[(i+1)%3],
                'grid':sdr_grid(None,*self.positions[i]),
                'next_grid':sdr_grid(None,*self.positions[(i+1)%3])}


def show_broadcast(parent):
    """Launch a separate non-blocking display from the host control window."""
    source=parent.engine
    if source is None:return None
    current=getattr(parent,'_live_broadcast',None)
    if current is not None and current.isVisible():
        current.raise_();current.activateWindow();return current
    status_path=os.environ.get('RADIO_ARCADE_RECEIVER_STATUS_FILE','/run/radio/tuning-status.json')
    board=BroadcastCanvas(source.live_games.snapshot,
                          lambda:read_status(status_path),parent=None)
    parent._live_broadcast=board
    board.show()
    return board


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,help='Local Arcade Live SQLite database, no radio required')
    p.add_argument('--status-file',default='/run/radio/tuning-status.json')
    p.add_argument('--demo',action='store_true',help='Synthetic players and receivers; never sends RF')
    p.add_argument('--demo-game',choices=('trivia','minority','geography','dx_checkin'),default='trivia',
                   help='First simulated minigame (requires --demo)')
    p.add_argument('--windowed',action='store_true')
    args=p.parse_args(argv)
    if args.demo and args.db:p.error('--demo and --db cannot be combined')
    app=QApplication.instance() or QApplication([])
    if args.demo:
        demo=DemoSource(game=args.demo_game)
        snapshot,receiver=demo.snapshot,demo.receiver
    else:
        from .live_games import LiveGames
        from .store import default_data_dir
        db=args.db or default_data_dir()/'radio-arcade.sqlite3.live.sqlite3'
        if not db.is_file():p.error(f'Live host database not found: {db}')
        live=LiveGames(db)
        snapshot=live.snapshot
        receiver=lambda:read_status(args.status_file)
    from .live_feed_http import start_from_env
    server=start_from_env(snapshot,receiver)
    if server:print(f'Arcade Live public read-only feed listening on {server.address[0]}:{server.address[1]}',flush=True)
    window=BroadcastCanvas(snapshot,receiver,demo=args.demo)
    window.show() if args.windowed else window.showFullScreen()
    try:return app.exec()
    finally:
        if server:server.close()
        if not args.demo:live.close()


if __name__=='__main__':
    raise SystemExit(main())
