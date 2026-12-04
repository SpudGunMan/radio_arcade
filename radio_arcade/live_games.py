"""Persistent one-way live game host; no network or RF operations here."""
from __future__ import annotations
import json
import random
import re
import secrets
import sqlite3
import threading
import time
from .wire import Kind, Packet

TRIVIA = 20
POINTS = 100
DEFAULT_MINUTES = 60
REVEAL_SECONDS = 90
# Original amateur-license practice questions, not an official exam pool.
QUESTIONS = (
("What is the unit of electrical resistance?", "Ohm", "Volt", "Watt", "Ampere"),
("What is the unit of frequency?", "Hertz", "Henry", "Farad", "Coulomb"),
("What is the approximate wavelength of a 150 MHz signal?", "2 meters", "20 meters", "0.2 meters", "200 meters"),
("What does a high SWR on a feed line indicate?", "An impedance mismatch", "Perfect matching", "High receiver sensitivity", "Low transmitter frequency"),
("Which component stores energy in a magnetic field?", "Inductor", "Capacitor", "Resistor", "Diode"),
("Which component stores energy in an electric field?", "Capacitor", "Inductor", "Fuse", "Transformer"),
("What is the current through a 10-ohm resistor connected to 12 volts?", "1.2 A", "120 A", "0.12 A", "22 A"),
("How much power is consumed by a device drawing 2 A at 12 V?", "24 W", "6 W", "14 W", "120 W"),
("What happens to the total resistance of identical resistors connected in parallel?", "It decreases", "It increases", "It stays the same", "It becomes infinite"),
("What does PTT stand for?", "Push to talk", "Power transmission test", "Peak tone tuning", "Phase tracking time"),
("What does an attenuator do to signal level?", "Reduces it", "Increases it", "Changes its frequency", "Converts FM to AM"),
("Which modulation varies the instantaneous frequency of a carrier?", "FM", "AM", "CW", "SSB"),
("What is the primary purpose of a fuse?", "Protect against excessive current", "Increase supply voltage", "Improve antenna gain", "Filter RF noise"),
("What does a dummy load allow you to do?", "Test a transmitter with minimal radiation", "Amplify a received signal", "Extend antenna coverage", "Decode digital signals"),
("What is the impedance of most amateur transmitter coaxial systems?", "50 ohms", "5 ohms", "600 ohms", "1 kilohm"),
("Which ionospheric region is commonly responsible for long-distance HF skywave?", "F region", "Troposphere", "Magnetosphere", "Ozone layer"),
("What does a band-pass filter do?", "Passes a range of frequencies", "Passes all frequencies equally", "Blocks all frequencies", "Converts RF into DC"),
("What is the approximate wavelength at 30 MHz?", "10 meters", "1 meter", "100 meters", "30 meters"),
("What does a typical amateur FM repeater do?", "Receives and retransmits on different frequencies", "Stores electrical charge", "Measures antenna impedance", "Generates only Morse code"),
("Which modulation is normally used for voice on amateur VHF FM repeaters?", "Frequency modulation", "Amplitude modulation", "On-off keying", "Single sideband"),
("What is a common purpose of a balun?", "Transition between balanced and unbalanced circuits", "Increase DC battery voltage", "Measure frequency", "Generate a callsign"),
("What is the approximate power ratio for a gain of 3 dB?", "2 to 1", "3 to 1", "10 to 1", "100 to 1"),
("What does SSB stand for?", "Single sideband", "Short signal burst", "Station service band", "Synchronous signal beacon"),
("What is the purpose of receiver squelch?", "Mute audio when no suitable signal is present", "Increase transmitter power", "Change antenna polarization", "Reduce feed-line resistance"),
("What is the approximate frequency of the 2-meter amateur band?", "144 MHz", "14 MHz", "440 MHz", "3.5 MHz"),
("What is the purpose of a heat sink?", "Transfer heat away from a component", "Increase current through a fuse", "Store electrical energy", "Match antenna impedance"),
("Which instrument measures voltage?", "Voltmeter", "Ammeter", "Wattmeter", "Frequency counter"),
("What does RF stand for?", "Radio frequency", "Resistance factor", "Repeater feed", "Receiver function"),
("What is the power ratio for a gain of 10 dB?", "10 to 1", "2 to 1", "3 to 1", "100 to 1"),
("Which antenna pattern radiates approximately equally in all azimuth directions?", "Omnidirectional", "Unidirectional", "Cardioid", "Bidirectional"),
)

def submission(source, code, answer):
    if not re.fullmatch(r"[0-9A-Fa-f]{8}", code) or int(code,16)==0:
        raise ValueError("Enter the eight-character round code shown on the stream")
    if answer not in ("A","B","C","D"):
        raise ValueError("Choose A, B, C or D")
    return Packet(TRIVIA,Kind.LIVE_SUBMISSION,int(code,16),0,0,source,"*",bytes((ord(answer)-65,)))

class LiveGames:
    def __init__(self, path, clock=time.time):
        self.clock=clock
        self.lock=threading.RLock()
        self.db=sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS live_events(id TEXT PRIMARY KEY, started REAL, ended REAL, minutes INTEGER);
            CREATE TABLE IF NOT EXISTS live_rounds(code INTEGER PRIMARY KEY, event TEXT, question INTEGER, choices TEXT, correct INTEGER, deadline REAL, revealed REAL);
            CREATE TABLE IF NOT EXISTS live_entries(code INTEGER, callsign TEXT, answer INTEGER, received REAL, PRIMARY KEY(code,callsign));
        """)
        self.db.commit()

    def _event(self):
        return self.db.execute("SELECT * FROM live_events ORDER BY started DESC,rowid DESC LIMIT 1").fetchone()

    def _new_round(self,event,minutes):
        seen={r[0] for r in self.db.execute("SELECT question FROM live_rounds WHERE event=?",(event,))}
        index=random.choice([i for i in range(len(QUESTIONS)) if i not in seen] or list(range(len(QUESTIONS))))
        order=list(range(4));random.shuffle(order)
        choices=[QUESTIONS[index][1+i] for i in order]
        while True:
            code=secrets.randbits(32)
            if code and not self.db.execute("SELECT 1 FROM live_rounds WHERE code=?",(code,)).fetchone():break
        # rowid for an INTEGER PRIMARY KEY equals the random code, not chronology.
        self.db.execute("INSERT INTO live_rounds VALUES(?,?,?,?,?,?,NULL)",(code,event,index,json.dumps(choices),order.index(0),self.clock()+minutes*60))

    def start(self,minutes=DEFAULT_MINUTES):
        if not 1<=minutes<=1440:raise ValueError("Question duration must be 1–1440 minutes")
        with self.lock,self.db:
            event=self._event()
            if event and event["ended"] is None:raise ValueError("End the current game before starting another")
            eid=secrets.token_hex(8)
            self.db.execute("INSERT INTO live_events VALUES(?,?,NULL,?)",(eid,self.clock(),minutes))
            self._new_round(eid,minutes)

    def _active(self):
        event=self._event()
        if not event:return None,None
        r=self.db.execute("SELECT * FROM live_rounds WHERE event=? ORDER BY deadline DESC LIMIT 1",(event["id"],)).fetchone()
        return event,r

    def reveal(self):
        with self.lock,self.db:
            e,r=self._active()
            if e and e["ended"] is None and r and r["revealed"] is None:
                self.db.execute("UPDATE live_rounds SET revealed=? WHERE code=?",(self.clock(),r["code"]))
                return True
            return False

    def end(self):
        with self.lock,self.db:
            e,r=self._active()
            if not e or e["ended"] is not None:return False
            self.reveal()
            self.db.execute("UPDATE live_events SET ended=? WHERE id=?",(self.clock(),e["id"]))
            return True

    def tick(self):
        with self.lock,self.db:
            e,r=self._active()
            if not e or e["ended"] is not None or not r:return False
            now=self.clock()
            if r["revealed"] is None and now>=r["deadline"]:return self.reveal()
            if r["revealed"] is not None and now>=r["revealed"]+REVEAL_SECONDS:
                self._new_round(e["id"],e["minutes"]);return True
            return False

    def receive(self,p):
        if (p.kind!=Kind.LIVE_SUBMISSION or p.game!=TRIVIA or p.destination!="*" or p.sequence or p.revision or p.flags
            or len(p.payload)!=1 or p.payload[0]>3 or not re.fullmatch(r"[A-Z0-9/-]{1,15}",p.source)):
            return False
        with self.lock,self.db:
            e,r=self._active()
            if not e or e["ended"] is not None or not r or r["code"]!=p.session or r["revealed"] is not None or self.clock()>=r["deadline"]:return False
            return self.db.execute("INSERT OR IGNORE INTO live_entries VALUES(?,?,?,?)",(p.session,p.source,p.payload[0],self.clock())).rowcount==1

    def _scores(self,event=None):
        sql="""SELECT callsign,COUNT(*)*? AS points FROM live_entries a JOIN live_rounds r ON a.code=r.code
            WHERE r.revealed IS NOT NULL AND a.answer=r.correct"""
        args=[POINTS]
        if event:sql+=" AND r.event=?";args.append(event)
        return [dict(x) for x in self.db.execute(sql+" GROUP BY callsign ORDER BY points DESC,callsign LIMIT 100",args)]

    def snapshot(self):
        with self.lock:
            e,r=self._active()
            result=dict(active=bool(e and e["ended"] is None),round=None,all_time=self._scores(),game=self._scores(e["id"]) if e else [])
            if r:
                revealed=r["revealed"] is not None
                entries=[dict(callsign=x["callsign"],**({"correct":x["answer"]==r["correct"]} if revealed else {})) for x in self.db.execute("SELECT * FROM live_entries WHERE code=? ORDER BY received,callsign",(r["code"],))]
                result["round"]=dict(code=f'{r["code"]:08X}',question=QUESTIONS[r["question"]][0],choices=json.loads(r["choices"]),deadline=r["deadline"],revealed=revealed,entries=entries,**({"correct":r["correct"]} if revealed else {}))
            return result

    def close(self):
        with self.lock:self.db.close()
