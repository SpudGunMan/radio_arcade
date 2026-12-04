from radio_arcade.live_games import LiveGames, submission, GAMES
from radio_arcade.live_presentation import countdown, VoteMotion, AchievementFeed

class Clock:
    def __init__(self):self.now=1000
    def __call__(self):return self.now
    def advance(self,n):self.now+=n

def test_countdowns_and_live_ballot_no_answer_leak(tmp_path):
    clock=Clock()
    host=LiveGames(tmp_path/"live.db",clock)
    host.start(1,mode="party",vote_minutes=1,reveal_seconds=2)
    data=host.snapshot()
    assert countdown(data,clock())==("ANSWERS CLOSE","01:00")
    assert "ballot" not in data and "counts" not in data["round"]
    host.reveal()
    assert countdown(host.snapshot(),clock())==("NEXT STAGE","00:02")
    clock.advance(2);host.tick()
    data=host.snapshot()
    assert countdown(data,clock())==("VOTE CLOSES","01:00")
    assert data["ballot"]["counts"]==[0]*len(GAMES) and data["ballot"]["leaders"]==[]
    motion=VoteMotion(clock)
    motion.update(data)
    p=submission("K1ABC",data["round"]["code"],"B")
    assert host.receive(p)
    assert not host.receive(p)
    data=host.snapshot()
    assert data["ballot"]=={"counts":[0,1,0,0],"total":1,"leaders":[1]}
    motion.update(data)
    assert motion.pulse(1) and motion.values()==[0,0,0,0]
    clock.advance(.35)
    assert 0<motion.values()[1]<1
    clock.advance(1.5)
    assert motion.values()==[0,1,0,0] and not motion.animating()
    assert "correct" not in data["round"]
    host.close()

def test_receiver_achievements_are_deduplicated(tmp_path):
    clock=Clock()
    host=LiveGames(tmp_path/"live.db",clock)
    host.start(1)
    feed=AchievementFeed(clock)
    assert feed.update(host.snapshot()) is None
    code=host.snapshot()["round"]["code"]
    p=submission("K1ABC",code,"A")
    assert host.receive(p,receiver="sdr1",band="20m")
    assert not host.receive(p,receiver="sdr1",band="20m")
    assert not host.receive(submission("K1ABC",code,"B"),receiver="sdr2",band="40m")
    assert host.receive(p,receiver="sdr2",band="40m")
    data=host.snapshot()
    assert len(data["round"]["entries"])==1
    assert [x["title"] for x in data["achievements"]]==["Answer received","New SDR","New band","New SDR","New band","SDR #2 this round"]
    assert feed.update(data)["title"]=="Answer received"
    clock.advance(3)
    assert feed.update(data)["title"]=="New SDR"
    host.reveal()
    assert not host.receive(p,receiver="sdr3",band="80m")
    host.close()

def test_manual_countdown_waits_for_host(tmp_path):
    clock=Clock()
    host=LiveGames(tmp_path/"live.db",clock)
    host.start(1,mode="manual")
    host.reveal()
    assert countdown(host.snapshot(),clock())==("NET CONTROLLER","WAITING")
    host.end()
    assert countdown(host.snapshot(),clock())==("EVENT COMPLETE","—")
    host.close()


def test_reception_celebration_independent_of_achievements_and_deduplicated():
    from radio_arcade.live_presentation import ReceptionCelebration
    clock=Clock(); feed=ReceptionCelebration(clock)
    data={'active':True,'round':{'code':'1ABC','entries':[{'callsign':'OLD'}]}}
    assert feed.update(data) is None
    data['round']['entries'] += [{'callsign':'K1ABC'},{'callsign':'K2ABC'},{'callsign':'K1ABC'}]
    assert feed.update(data)==('K1ABC','ANSWER RECEIVED','1ABC')
    assert len(feed.queue)==1
    clock.advance(4.5);assert feed.update(data)==('K2ABC','ANSWER RECEIVED','1ABC')
    clock.advance(4.5);assert feed.update(data) is None
    data['round']={'code':'3ABC','voting':True,'entries':[{'callsign':'K1ABC'}]}
    assert feed.update(data)==('K1ABC','VOTE RECEIVED','3ABC')
