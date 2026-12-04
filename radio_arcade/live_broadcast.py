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
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen, QBrush
from PySide6.QtWidgets import QApplication, QWidget
from .live_presentation import countdown, VoteMotion, AchievementFeed
from .live_receivers import next_switch, read_status

BG="#07121F"; SURFACE="#102437"; PANEL="#152C42"; STROKE="#315066"
INK="#EFF9FE"; MUTED="#92B1C7"; MINT="#46E7B6"; GOLD="#FFCB67"
BLUE="#55B9FF"; PINK="#FF81AD"; PURPLE="#BDA5FF"
ACCENTS=[MINT, BLUE, GOLD, PINK]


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
        code=r.get('code'), title=r.get('title') or 'The party is getting started',
        prompt=r.get('question') or 'Waiting for the next game', choices=r.get('choices',[]),
        voting=voting, revealed=r.get('revealed',False), counts=counts,
        leaders=leaders, total=sum(counts),
        scores=data.get('game',[]), all_time=data.get('all_time',[]),
        achievements=data.get('achievements',[]), submissions=len(r.get('entries',[])),
        receiver=rx.get('receiver') or 'Receiver not reported',
        band=rx.get('band') or data.get('band'),
        switch=switch, rx_state=rx.get('state') or 'idle',
        mode=data.get('mode') or 'standby')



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
        self.motion=VoteMotion()
        self.feed=AchievementFeed()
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
            painter=QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing,True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing,True)
            painter.scale(self.width()/1920,self.height()/1080)
            self.draw_board(painter,display,notice)
            painter.end()
        except Exception as exc:
            # Keep rendering alive after a transient SQLite/receiver-status error.
            p=QPainter(self)
            p.fillRect(self.rect(),QColor(BG))
            p.setPen(QColor(GOLD));p.drawText(20,40,'Broadcast state temporarily unavailable')
            p.end()
            self._last_draw_error=str(exc)

    def draw_board(self,p,d,notice):
        grad=QLinearGradient(0,0,1920,1080)
        grad.setColorAt(0,QColor('#071524'));grad.setColorAt(.65,QColor('#0B2033'))
        grad.setColorAt(1,QColor('#121C36'))
        p.fillRect(QRectF(0,0,1920,1080),QBrush(grad))
        p.setPen(QPen(QColor('#193349'),1))
        for x in range(0,1921,64):p.drawLine(x,0,x,1080)
        for y in range(0,1081,64):p.drawLine(0,y,1920,y)
        self.box(p,36,30,1848,118,'#10273C',STROKE,24)
        self.box(p,61,53,13,72,MINT,None,6)
        self.text(p,93,51,'RADIO',25,BLUE,True)
        self.text(p,90,78,'ARCADE LIVE',42,INK,True)
        self.text(p,950,55,'ON THE AIR  /  IN THE GAME',20,MUTED,True)
        self.text(p,950,94,f'{d["mode"].upper()}  •  {d["title"].upper()}',19,MINT,True,max_width=670)
        self.box(p,1690,63,160,51,'#273850',GOLD,15)
        self.text(p,1770,74,'DEMO' if self.demo else 'LIVE BOARD',17,GOLD,True,align='right')
        # Major event and phase countdown, always visible.
        self.box(p,36,170,1256,259,SURFACE,STROKE,23)
        phase=d['phase']
        label=d['label']
        seconds=self._seconds(d['timer'])
        urgent=seconds is not None and seconds<=10 and phase in ('voting','accepting','reveal')
        beat=.5+.5*math.sin(time.monotonic()*5) if urgent else 0
        timer_colour=PINK if urgent and beat>.4 else GOLD
        self.text(p,71,201,label,24,MINT,True)
        self.text(p,70,234,d['timer'],108,timer_colour,True,max_width=800)
        self.text(p,78,349,'GAME CODE  '+(d['code'] or '—'),22,MUTED,True)
        instruction='VOTE' if d['voting'] else 'ANSWER'
        self.text(p,78,392,f'{instruction} IN RADIO ARCADE  ›  LIVE GAMES  ›  A–D',18,MINT,True)
        self.text(p,820,359,'VOTES' if d['voting'] else 'ENTRIES',15,MUTED,True)
        self.text(p,1007,374,str(d['total'] if d['voting'] else d['submissions']),35,MINT,True,align='right')
        # Right rail: rankings and special achievements.
        self.box(p,1314,170,570,705,SURFACE,STROKE,23)
        self.text(p,1351,203,'🏆  EVENT LEADERBOARD',27,GOLD,True)
        scores=d['scores'][:5]
        if scores:
            for i,row in enumerate(scores):
                y=257+i*76
                self.box(p,1347,y,510,65,'#18364A' if i==0 else '#142B3D',GOLD if i==0 else STROKE,12)
                self.text(p,1362,y+12,f'{i+1:02d}',28,GOLD if i==0 else MUTED,True)
                self.text(p,1422,y+13,row.get('callsign','?'),23,INK,True,max_width=280)
                self.text(p,1823,y+12,str(row.get('points',0)),26,MINT,True,align='right')
        else:
            self.text(p,1380,310,'Your callsign could be first!',21,MUTED)
            self.text(p,1380,348,'Earn points by playing rounds.',18,MUTED)
        self.box(p,1348,669,502,174,'#18354A',STROKE,15)
        self.text(p,1371,686,'✦  ACHIEVEMENT UNLOCKED',19,MINT,True)
        if notice:
            # Soft entrance pulse lasts under half a second, never flashes.
            self.box(p,1367,723,470,111,'#18483E',MINT,13,1+round(self.feed.emphasis()*3))
            self.text(p,1381,728,notice.get('callsign','?'),25,INK,True,max_width=200)
            self.text(p,1807,734,notice.get('title',''),16,GOLD,True,align='right')
            self.wrapped(p,1382,776,notice.get('detail',''),435,50,size=17,
                         min_size=13,max_lines=2,color=MUTED,bold=False)
        else:
            self.text(p,1379,740,'New bands  •  New SDRs',20,MUTED)
            self.text(p,1379,781,'Achievements appear as they happen.',17,MUTED)
        # Round prompt and answer ballot.
        self.box(p,36,448,1256,427,SURFACE,STROKE,23)
        self.text(p,72,471,d['title'].upper(),23,PURPLE,True,max_width=1165)
        # The question and choices have separate, measured wrapping regions.
        # Never draw options across the tally/leaderboard column.
        self.wrapped(p,72,506,d['prompt'],1178,92,size=27,min_size=16,
                     max_lines=3,color=INK,bold=True)
        if not d['choices']:
            self.text(p,110,648,'NEXT ROUND STARTING SOON',33,MUTED,True)
        else:
            options=d['choices'][:4]
            active_vote=self.motion.values() if d['voting'] else []
            for i,choice in enumerate(options):
                y=606+i*63
                leading=i in d['leaders']
                just_changed=d['voting'] and self.motion.pulse(i)
                accent=ACCENTS[i]
                highlight=MINT if leading else accent
                stroke=highlight if leading or just_changed else '#345164'
                self.box(p,72,y,1182,58,'#1C354B' if leading else '#182D41',stroke,11,2 if leading or just_changed else 1)
                if d['voting']:
                    fraction=active_vote[i] if i<len(active_vote) else 0
                    if fraction>0:self.box(p,75,y+4,max(3,1176*fraction),50,'#245B58' if leading else '#293F63',None,9)
                self.box(p,82,y+9,41,40,highlight,None,9)
                self.text(p,92,y+15,chr(65+i),19,BG,True)
                # The answer takes its own space; markers and counts occupy
                # a fixed, non-overlapping right-hand segment.
                answer_width=757 if d['voting'] else 975
                point_size,lines,line_height=self.fitted_lines(choice,answer_width,50,
                                        size=19,min_size=13,max_lines=2,bold=True)
                top=y+max(3,(58-len(lines)*line_height)/2)
                for j,line in enumerate(lines):
                    self.text(p,140,top+j*line_height,line,point_size,INK,True)
                if d['voting']:
                    count=d['counts'][i] if i<len(d['counts']) else 0
                    if leading or just_changed:
                        badge='LEADING' if leading else 'NEW VOTE'
                        self.box(p,914,y+15,111,27,'#164C45' if leading else '#5A4723',None,8)
                        self.text(p,926,y+18,badge,12,MINT if leading else GOLD,True)
                    # Always right aligned and bounded strictly after badge.
                    self.text(p,1221,y+14,vote_tally_label(count,d['total']),18,highlight,True,align='right')
                elif d['revealed'] and leading:
                    self.text(p,1221,y+15,'✓  WINNER',17,MINT,True,align='right')
        # SDR status: only show a countdown if an upstream controller reports one.
        self.box(p,36,895,1848,153,'#10283B',STROKE,24)
        self.text(p,72,914,'RECEIVING ON',16,MUTED,True)
        self.wrapped(p,72,940,d['receiver'],620,58,size=24,min_size=15,
                     max_lines=2,color=INK,bold=True)
        self.text(p,72,1007,(d['band'] or 'BAND NOT REPORTED')+'  •  '+d['rx_state'].replace('_',' ').upper(),16,MINT,True,max_width=640)
        self.box(p,760,911,1091,117,'#173248',STROKE,17)
        self.text(p,788,922,'NEXT SDR SWITCH  •  PLANNED',17,MUTED,True)
        switch=d['switch']
        if switch:
            self.text(p,789,950,switch['label'],46,GOLD,True)
            self.wrapped(p,1090,954,switch['next'],718,60,size=22,
                         min_size=14,max_lines=2,color=INK,bold=True)
        else:
            self.text(p,788,960,'NO SWITCH SCHEDULE REPORTED',24,MUTED,True)
        # Faint entrance line, not a fabricated transition deadline.
        age=time.monotonic()-self.phase_time
        if age<1.8:
            p.setPen(QPen(QColor(MINT),4))
            p.drawLine(38,440,38+round(1252*min(1,age/1.8)),440)

    @staticmethod
    def _seconds(value):
        try:
            pieces=[int(x) for x in value.split(':')]
            return sum(v*60**i for i,v in enumerate(reversed(pieces)))
        except (AttributeError,ValueError):return None


class DemoSource:
    """Explicit synthetic local display for preview; not attached to RF."""
    def __init__(self):
        from .live_games import LiveGames
        self.base=time.time()
        self.start=time.monotonic()
        self.clock=lambda:self.base+(time.monotonic()-self.start)*2.0
        self.live=LiveGames(':memory:',self.clock)
        self.live.start(1,mode='party',game='trivia',bands=['40m','20m','2m'],vote_minutes=1,reveal_seconds=9)
        self.sent=set()
        self.receivers=['North Pacific SDR','Cascade Mountains SDR','Atlantic Coast SDR']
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
                    answer='ABCD'[(i+int(r['code'][-1],16))%len(r['choices'])]
                    packet=submission(['AG7SU','K7ABC','N0AAA','W7XYZ','VE7ABC','K6AAA'][i],r['code'],answer)
                    self.live.receive(packet,receiver=f'kiwi-{i%3}',band=['40m','20m','2m'][i%3])
                    self.sent.add(key)
        return self.live.snapshot()
    def receiver(self):
        elapsed=time.monotonic()-self.start
        i=int(elapsed//30)%3
        return {'state':'kiwi_requested','receiver':self.receivers[i],
                'band':['40m','20m','2m'][i], 'jump_at':time.time()+30-elapsed%30,
                'next_receiver':self.receivers[(i+1)%3]}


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
    p.add_argument('--windowed',action='store_true')
    args=p.parse_args(argv)
    if args.demo and args.db:p.error('--demo and --db cannot be combined')
    app=QApplication.instance() or QApplication([])
    if args.demo:
        demo=DemoSource()
        snapshot,receiver=demo.snapshot,demo.receiver
    else:
        from .live_games import LiveGames
        from .store import default_data_dir
        db=args.db or default_data_dir()/'radio-arcade.sqlite3.live.sqlite3'
        if not db.is_file():p.error(f'Live host database not found: {db}')
        live=LiveGames(db)
        snapshot=live.snapshot
        receiver=lambda:read_status(args.status_file)
    window=BroadcastCanvas(snapshot,receiver,demo=args.demo)
    window.show() if args.windowed else window.showFullScreen()
    return app.exec()


if __name__=='__main__':
    raise SystemExit(main())
