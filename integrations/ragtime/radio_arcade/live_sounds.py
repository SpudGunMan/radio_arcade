"""Short original arcade cues, routed only to an explicitly selected effects sink."""
import math
import struct
from PySide6.QtCore import QObject,QProcess,QProcessEnvironment

SINK='broadcast_fx'
SERVER='unix:/run/radio/pulse/native'
RATE=48000
NOTES={
    'received':((659,.065),(880,.095)),
    'round':((440,.09),(554,.09),(659,.13)),
    'reveal':((523,.1),(659,.1),(784,.1),(1047,.22)),
}

def pcm(name):
    result=bytearray()
    for frequency,seconds in NOTES[name]:
        count=round(RATE*seconds)
        for i in range(count):
            t=i/RATE
            envelope=min(1,t/.006,(count-i)/RATE/.035)
            sample=(math.sin(2*math.pi*frequency*t)+.18*math.sin(4*math.pi*frequency*t))/1.18
            result.extend(struct.pack('<h',round(32767*.18*envelope*sample)))
    return bytes(result)

class CueEvents:
    """No replay on startup or repeated sounds from painting the same snapshot."""
    def __init__(self):
        self.key=None
        self.seen=set()
        self.initial=True
        self.revealed=False

    def update(self,data):
        r=data.get('round') or {}
        key=r.get('code') if data.get('active') else None
        calls={x['callsign'] for x in r.get('entries',[]) if x.get('callsign')}
        revealed=bool(r.get('revealed'))
        event=None
        if not self.initial and key:
            if key!=self.key:event='round'
            elif revealed and not self.revealed:event='reveal'
            elif calls-self.seen and not revealed:event='received'
        self.initial=False
        self.key=key
        self.seen=calls
        self.revealed=revealed
        return event

class BroadcastSounds(QObject):
    def __init__(self,parent=None,*,enabled=False):
        super().__init__(parent)
        self.enabled=enabled
        self.events=CueEvents()
        self.process=QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedErrorChannel)
        env=QProcessEnvironment.systemEnvironment()
        env.insert('PULSE_SERVER',SERVER)
        self.process.setProcessEnvironment(env)
        self.process.started.connect(self._write)
        self.buffer=b''

    def _write(self):
        self.process.write(self.buffer)
        self.process.closeWriteChannel()

    def update(self,data):
        cue=self.events.update(data)
        if not self.enabled or not cue:return
        # Coalesce bursts rather than overlapping or delaying old sound effects.
        if self.process.state()!=QProcess.ProcessState.NotRunning:return
        self.buffer=pcm(cue)
        self.process.start('pacat',['--playback','--device='+SINK,'--raw','--format=s16le',
                                   '--rate='+str(RATE),'--channels=1','--latency-msec=50'])
