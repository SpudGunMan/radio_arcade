"""Last revealed question remains readable, without leaking active answers."""
from __future__ import annotations
import pytest
from radio_arcade.live_games import LiveGames,submission
from radio_arcade.live_geography import markers_for_code
from radio_arcade.live_dx import checkin_packet
from radio_arcade.live_broadcast import presentation_model


class Clock:
    def __init__(self):self.now=1000.
    def __call__(self):return self.now
    def advance(self,seconds):self.now+=seconds


def test_trivia_answer_visible_during_party_ballots_and_next_game(tmp_path,monkeypatch):
    monkeypatch.setattr("radio_arcade.live_games.random.sample",lambda games,n:games[:n])
    clock=Clock();path=tmp_path/'live.db'
    host=LiveGames(path,clock)
    host.start(1,mode='party',game='trivia',bands=['20m','40m'],vote_minutes=1,reveal_seconds=2)
    first=host.snapshot()['round']
    assert host.snapshot()['last_result'] is None
    correct=host.db.execute('SELECT correct FROM live_rounds WHERE code=?',(int(first['code'],16),)).fetchone()[0]
    # The answer is in the host's private table, but NEVER the public snapshot.
    assert 'correct' not in first
    assert host.snapshot()['last_result'] is None
    assert host.receive(submission('AG7SU',first['code'],'ABCD'[correct]))
    assert host.snapshot()['last_result'] is None
    assert host.reveal()
    result=host.snapshot()['last_result']
    assert result['code']==first['code']
    assert result['title']=='Amateur Radio Trivia'
    assert result['question']==first['question']
    assert result['answer']==f"{'ABCD'[correct]} · {first['choices'][correct]}"
    assert presentation_model(host.snapshot())['last_result']==result
    host.close()
    host=LiveGames(path,clock)
    assert host.snapshot()['last_result']==result  # persisted after restart
    clock.advance(2);assert host.tick()
    game_vote=host.snapshot()
    assert game_vote['round']['game_key']=='game_vote'
    assert game_vote['last_result']==result
    assert host.receive(submission('K7ABC',game_vote['round']['code'],'B'))
    clock.advance(60);assert host.tick()
    assert host.snapshot()['last_result']==result
    clock.advance(2);assert host.tick()
    band_vote=host.snapshot()
    assert band_vote['round']['game_key']=='band_vote'
    assert band_vote['last_result']==result
    assert host.receive(submission('K7ABC',band_vote['round']['code'],'B'))
    clock.advance(60);assert host.tick()
    clock.advance(2);assert host.tick()
    next_game=host.snapshot()
    assert next_game['round']['game_key']=='minority'
    assert next_game['last_result']==result
    assert not next_game['round']['revealed']
    assert 'winners' not in next_game['round']
    # Once a new tournament is created, old answers are not carried over.
    assert host.end()
    host.start(1,mode='fixed')
    assert host.snapshot()['last_result'] is None
    host.close()


def test_minority_multiple_winners_and_tie_notice(tmp_path):
    clock=Clock();host=LiveGames(tmp_path/'live.db',clock)
    host.start(1,game='minority')
    code=host.snapshot()['round']['code']
    for call,answer in [('A1ABC','A'),('A2ABC','A'),('B1ABC','B'),('C1ABC','C')]:
        assert host.receive(submission(call,code,answer))
    assert host.reveal()
    last=host.snapshot()['last_result']
    assert 'B · Moon' in last['answer']
    assert 'C · Star' in last['answer']
    assert last['question']=='Choose the least popular option!'
    host.end();host.start(1,game='minority')
    assert host.reveal()
    assert host.snapshot()['last_result']['answer']=='No minority winner (tie or too few choices)'
    host.close()


def test_globus_previous_result_has_clue_and_country(tmp_path):
    host=LiveGames(tmp_path/'geo.db',Clock())
    host.start(1,game='geography')
    round_=host.snapshot()['round']
    assert host.snapshot()['last_result'] is None
    host.reveal()
    last=host.snapshot()['last_result']
    assert last['question']==round_['question']
    index=host.snapshot()['round']['geo']['answer']
    country=markers_for_code(round_['code'])[index].answer
    assert last['answer']==f"{'ABCD'[index]} · {country}"
    host.close()


def test_dx_previous_result_reflects_best_real_receiver(tmp_path):
    host=LiveGames(tmp_path/'dx.db',Clock())
    host.start(1,game='dx_checkin')
    code=host.snapshot()['round']['code']
    assert host.receive(checkin_packet('AG7SU',code,'CN85'))
    # An unlocated check-in does not fabricate a distance.
    assert host.reveal()
    assert host.snapshot()['last_result']['answer']=='No scored check-ins this round'
    host.end();host.start(1,game='dx_checkin')
    code=host.snapshot()['round']['code']
    assert host.receive(checkin_packet('AG7SU',code,'CN85'),receiver='Berlin Kiwi',band='20m',receiver_lat=52,receiver_lon=13)
    assert host.reveal()
    previous=host.snapshot()['last_result']
    assert 'AG7SU' in previous['answer']
    assert 'km via Berlin Kiwi' in previous['answer']
    assert 'Longest Check-In' in previous['title']
    host.close()


def test_no_completed_round_or_prior_event_does_not_show_result(tmp_path):
    host=LiveGames(tmp_path/'empty.db',Clock())
    assert host.snapshot()['last_result'] is None
    host.start(1,game='trivia')
    assert host.snapshot()['last_result'] is None
    host.close()


def test_broadcast_renders_previous_result_without_covering_glory():
    qt=pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage
    from radio_arcade.live_broadcast import BroadcastCanvas
    import time
    app=QApplication.instance() or QApplication([])
    state={'active':True,'phase':'accepting','transition_at':time.time()+60,
           'mode':'party','band':'40m','achievements':[],
           'game':[{'callsign':f'K{i}ABC','points':100-i} for i in range(5)],
           'round':{'code':'1ABE','game_key':'trivia','title':'Amateur Radio Trivia',
                    'question':'Current secret question','choices':['A','B','C','D'],
                    'voting':False,'revealed':False,'entries':[]},
           'last_result':{'code':'1ABC','game_key':'trivia','title':'Amateur Radio Trivia',
                    'question':'What is the approximate wavelength of a 150 MHz signal?',
                    'answer':'B · 2 meters','revealed_at':time.time()-20}}
    class Probe(BroadcastCanvas):
        def __init__(self,*args,**kwargs):
            self.seen=[]
            super().__init__(*args,**kwargs)
        def wrapped(self,p,x,y,value,width,height,**kwargs):
            self.seen.append((x,y,str(value)))
            return super().wrapped(p,x,y,value,width,height,**kwargs)
    board=Probe(lambda:state,lambda:{},demo=True)
    for size in ((960,540),(1280,720),(1920,1080)):
        board.resize(*size);board.show();app.processEvents()
        image=QImage(*size,QImage.Format.Format_RGB32);board.render(image)
        assert not hasattr(board,'_last_draw_error'),getattr(board,'_last_draw_error',None)
        assert any(x==1340 and y==819 and v==state['last_result']['answer'] for x,y,v in board.seen)
        assert any(x==72 and y==389 and v==state['round']['question'] for x,y,v in board.seen)
    board.close()


def test_round_awards_are_exact_and_only_visible_after_reveal(tmp_path):
    host=LiveGames(tmp_path/'awards.db',Clock());host.start(1,game='trivia')
    r=host.snapshot()['round'];correct=host.db.execute('SELECT correct FROM live_rounds WHERE code=?',(int(r['code'],16),)).fetchone()[0]
    host.receive(submission('K1ABC',r['code'],'ABCD'[correct]))
    host.receive(submission('K2ABC',r['code'],'ABCD'[(correct+1)%len(r['choices'])]))
    assert host.snapshot()['last_result'] is None
    host.reveal();assert host.snapshot()['last_result']['awards']==[{'callsign':'K1ABC','points':100},{'callsign':'K2ABC','points':0}]
    host.close()
