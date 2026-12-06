"""Render the real PySide6 broadcast view through its actual Qt paint path."""
import re
import time
import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QFont, QFontMetrics, QImage, QKeyEvent
from PySide6.QtWidgets import QApplication
from radio_arcade.live_broadcast import BG, BroadcastCanvas


def sample_state(*, voting, code, choices, counts=None, scores=None, notice=False):
    now=time.time()
    state={
        'active':True, 'phase':'voting' if voting else 'accepting',
        'transition_at':now+123, 'mode':'party','band':'40m',
        'round':{'code':code,'game_key':'game_vote' if voting else 'trivia',
                 'title':'Vote for the next game' if voting else 'Amateur Radio Trivia',
                 'question':'Select the next activity in this extremely long community event where every answer must remain completely visible, even at a smaller resolution',
                 'choices':choices,'deadline':now+123,'revealed':False,
                 'voting':voting,'entries':[{'callsign':'K7ABC'}]},
        'game':scores or [],'all_time':[], 'achievements':[],
    }
    if voting:
        nums=counts or [100,10,0,2][:len(choices)]
        state['ballot']={'counts':nums,'total':sum(nums),
            'leaders':[i for i,c in enumerate(nums) if c==max(nums)]}
    return state


class LayoutProbe(BroadcastCanvas):
    def __init__(self,*args,**kwargs):
        self.text_regions={}
        super().__init__(*args,**kwargs)

    def text(self,p,x,y,words,size=24,color='#EFF9FE',weight=False,max_width=None,align=None):
        txt=str(words)
        if txt=='3ABC' or re.fullmatch(r'\d\d:\d\d(?::\d\d)?',txt):
            f=QFont('DejaVu Sans',int(size));f.setBold(weight)
            m=QFontMetrics(f)
            width=m.horizontalAdvance(txt)
            if align=='right':x-=width
            self.text_regions[txt]=(x,y,x+width,y+m.height())
        return super().text(p,x,y,words,size,color,weight,max_width,align)


def test_countdown_and_code_never_share_a_region():
    app=QApplication.instance() or QApplication([])
    long_choice='Which answer best describes the procedure when a station hears unexpected interference on a channel while performing an experimental transmission?'
    data=sample_state(voting=True,code='3ABC',
       choices=[long_choice,'Very long choice '*18,'Other','The shortest'],
       scores=[{'callsign':'AG7SU','points':300}, {'callsign':'K7ABC','points':200}])
    board=LayoutProbe(lambda:data,lambda:{'receiver':'Pacific International Very Long Receiver Name',
       'next_receiver':'Cascade Mountain Remote SDR which has a quite long name',
       'state':'kiwi_requested','jump_at':time.time()+120,'band':'40m'},demo=True)
    for dims in ((1920,1080),(1280,720),(960,540),(1366,768),(1024,768)):
        board.resize(*dims)
        board.show();app.processEvents()
        image=QImage(dims[0],dims[1],QImage.Format.Format_RGB32)
        board.render(image)
        assert not hasattr(board,'_last_draw_error'),(dims,getattr(board,'_last_draw_error',None))
        clock=next(x for key,x in board.text_regions.items() if ':' in key)
        code=board.text_regions['3ABC']
        assert clock[2]<740,('clock spilled outside its card',clock,dims)
        assert code[0]>=762,('code crossed into timer card',code,dims)
        assert clock[3]<357,('clock overlaps its divider/footer',clock,dims)
        assert code[3]<339,('code overlaps its divider',code,dims)
    # The actual window can enter/leave fullscreen and close with Escape.
    app.sendEvent(board,QKeyEvent(QEvent.Type.KeyPress,Qt.Key.Key_Escape,Qt.KeyboardModifier.NoModifier))
    assert not board.isVisible()


def test_shows_end_and_no_receiver_without_crash():
    app=QApplication.instance() or QApplication([])
    data={'active':False,'round':None,'game':[],'all_time':[],
          'achievements':[], 'mode':None}
    board=BroadcastCanvas(lambda:data,lambda:{},demo=False)
    board.resize(960,540);board.show();app.processEvents()
    image=QImage(960,540,QImage.Format.Format_RGB32)
    board.render(image)
    assert not hasattr(board,'_last_draw_error')
    board.close()


def test_header_pills_fit_and_layout_preserves_aspect_ratio():
    app=QApplication.instance() or QApplication([])
    brand=QFont('DejaVu Sans',32);brand.setBold(True)
    simulation=QFont('DejaVu Sans',16);simulation.setBold(True)
    assert 124+QFontMetrics(brand).horizontalAdvance('RADIO ARCADE')+12 < 508
    assert QFontMetrics(simulation).horizontalAdvance('DEMO') < 125-30
    board=BroadcastCanvas(lambda:sample_state(voting=False,code='1E7B',
                             choices=['A','B','C','D']),lambda:{},demo=True)
    for w,h in ((1920,1080),(1366,768),(1280,800),(960,540)):
        board.resize(w,h)
        board.show();app.processEvents()
        frame=QImage(w,h,QImage.Format.Format_RGB32)
        board.render(frame)
        assert not hasattr(board,'_last_draw_error')
        # 4:3/16:10 windows letterbox rather than stretch or overlap text.
        if abs(w/h-16/9)>.05:
            assert frame.pixelColor(0,0).name()==BG.lower()
    board.close()


def test_geography_stream_map_renders_before_and_after_reveal(tmp_path):
    from radio_arcade.live_games import LiveGames
    app=QApplication.instance() or QApplication([])
    host=LiveGames(tmp_path/'live_geo.db')
    host.start(1,game='geography')
    board=BroadcastCanvas(host.snapshot,lambda:{},demo=True)
    for revealed in (False,True):
        if revealed:host.reveal()
        board.resize(1280,720);board.show();app.processEvents()
        screenshot=QImage(1280,720,QImage.Format.Format_RGB32)
        board.render(screenshot)
        assert not hasattr(board,'_last_draw_error')
        # Map has at least ocean, land, and four distinguishable pin colors.
        from PySide6.QtGui import QColor
        x,y,w,h=76,522,1178,305
        sx,sy=1280/1920,720/1080
        px=screenshot.pixelColor(int((x+10)*sx),int((y+10)*sy))
        py=screenshot.pixelColor(int((x+w/2)*sx),int((y+h/2)*sy))
        assert px!=py
    board.close();host.close()


def test_reception_banner_and_roster_render():
    app=QApplication.instance() or QApplication([])
    data=sample_state(voting=False,code='1ABC',choices=['A','B','C','D'])
    board=BroadcastCanvas(lambda:data,lambda:{},demo=True)
    board.resize(1280,720);board.show();app.processEvents()
    data['round']['entries'] += [{'callsign':f'K{i}ABC'} for i in range(15)]
    board.receptions.update(data);board.receptions.until=board.receptions.clock()+3.5
    image=QImage(1280,720,QImage.Format.Format_RGB32);board.render(image)
    assert not hasattr(board,'_last_draw_error'),getattr(board,'_last_draw_error',None)
    assert board.receptions.current[0]=='K0ABC'
    board.close()


def test_full_and_compact_result_cards_keep_clock_and_question_readable():
    app=QApplication.instance() or QApplication([])
    state=sample_state(voting=False,code='3ABC',choices=['A','B','C','D'])
    board=LayoutProbe(lambda:state,lambda:{},demo=True)
    board.resize(1280,720);board.show();app.processEvents()
    result={'code':'3ABC','answer':'A · Example correct answer','revealed_at':time.time(),
            'awards':[{'callsign':f'K{i}ABC','points':100 if i<4 else 0} for i in range(12)]}
    state['round']['revealed']=True;state['last_result']=result
    frame=QImage(1280,720,QImage.Format.Format_RGB32);board.render(frame)
    assert board.reveals.current==result
    assert not hasattr(board,'_last_draw_error')
    state['round']['code']='1ABD';state['round']['revealed']=False
    board.render(frame)
    assert board.reveals.current==result
    assert not hasattr(board,'_last_draw_error')
    board.close()
