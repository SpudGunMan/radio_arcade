"""Accelerated, RF-free host and tournament regression tests."""
import sqlite3
from radio_arcade.live_games import LiveGames, submission
from radio_arcade.wire import encode, decode

class Clock:
    def __init__(self): self.now = 1000
    def __call__(self): return self.now
    def advance(self, n): self.now += n

def answer(host, call, choice):
    return host.receive(decode(encode(submission(call, host.snapshot()["round"]["code"], choice))))

def test_party_game_and_band_votes_persist_and_do_not_score(tmp_path,monkeypatch):
    monkeypatch.setattr("radio_arcade.live_games.random.sample",lambda games,n:games[:n])
    clock = Clock()
    path = tmp_path / "live.db"
    host = LiveGames(path, clock)
    host.start(1, mode="party", game="minority", bands=["20m","40m"], vote_minutes=1, reveal_seconds=2)
    code = host.snapshot()["round"]["code"]
    assert answer(host,"K1ABC","A")
    assert answer(host,"K2ABC","B")
    assert answer(host,"K3ABC","B")
    assert not answer(host,"K1ABC","C")
    assert "counts" not in host.snapshot()["round"]
    assert host.snapshot()["game"] == []
    host.close()
    host = LiveGames(path, clock)
    assert host.snapshot()["round"]["code"] == code
    clock.advance(60)
    assert host.tick()
    assert host.snapshot()["round"]["winners"] == [0]
    assert host.snapshot()["game"] == [{"callsign":"K1ABC","points":100}]
    clock.advance(2)
    assert host.tick()
    assert host.snapshot()["round"]["game_key"] == "game_vote"
    assert answer(host,"K1ABC","A")
    assert not answer(host,"K1ABC","D")
    clock.advance(60)
    assert host.tick()
    clock.advance(2)
    assert host.tick()
    assert host.snapshot()["round"]["game_key"] == "band_vote"
    assert answer(host,"K2ABC","B")
    clock.advance(60)
    assert host.tick()
    assert host.snapshot()["band"] == "40m"
    clock.advance(2)
    assert host.tick()
    assert host.snapshot()["round"]["game_key"] == "trivia"
    assert host.snapshot()["game"] == [{"callsign":"K1ABC","points":100}]
    assert not host.receive(submission("K4ABC",code,"A"))
    host.close()

def test_manual_rounds_and_fixed_event_end(tmp_path):
    clock = Clock()
    host = LiveGames(tmp_path/"live.db", clock)
    host.start(1,mode="manual", bands=["20m","40m"])
    assert not host.next_round("minority")
    assert host.reveal()
    clock.advance(120)
    assert not host.tick()
    assert host.next_round("minority","40m")
    assert host.snapshot()["round"]["game_key"] == "minority"
    assert host.snapshot()["band"] == "40m"
    assert host.end()
    host.start(10,mode="fixed",duration_minutes=1)
    assert host.snapshot()["round"]["deadline"] == clock.now+60
    clock.advance(60)
    assert not answer(host,"K1ABC","A")
    assert host.tick()
    assert not host.snapshot()["active"]
    host.close()

def test_migrate_existing_trivia_scores(tmp_path):
    path=tmp_path/"legacy.db"
    db=sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE live_events(id TEXT PRIMARY KEY, started REAL, ended REAL, minutes INTEGER);
        CREATE TABLE live_rounds(code INTEGER PRIMARY KEY, event TEXT, question INTEGER, choices TEXT, correct INTEGER, deadline REAL, revealed REAL);
        CREATE TABLE live_entries(code INTEGER, callsign TEXT, answer INTEGER, received REAL, PRIMARY KEY(code,callsign));
        INSERT INTO live_events VALUES('old',1,2,1);
        INSERT INTO live_rounds VALUES(123,'old',0,'["Ohm","Volt","Watt","Ampere"]',0,2,2);
        INSERT INTO live_entries VALUES(123,'K1ABC',0,1);
    """)
    db.commit(); db.close()
    host=LiveGames(path,Clock())
    assert host.snapshot()["all_time"] == [{"callsign":"K1ABC","points":100}]
    assert host.snapshot()["round"]["correct"] == 0
    host.start(1)
    assert host.snapshot()["game"] == []
    assert host.snapshot()["all_time"] == [{"callsign":"K1ABC","points":100}]
    host.close()

def test_minority_tie_no_points(tmp_path):
    host=LiveGames(tmp_path/"live.db",Clock())
    host.start(1,game="minority")
    assert answer(host,"K1ABC","A")
    assert answer(host,"K2ABC","B")
    host.reveal()
    assert host.snapshot()["round"]["winners"] == []
    assert host.snapshot()["game"] == []
    host.close()
