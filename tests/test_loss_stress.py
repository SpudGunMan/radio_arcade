"""Deterministic, virtual-time loss tests using real wire codecs and durable outboxes.

No modem, network sockets, or RF. Clean initial invitation isolates turn recovery.
"""
from collections import Counter
import heapq
from pathlib import Path
import random
import time
from unittest.mock import patch
import pytest
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind, CompactFrame, decode

class Radio:
    supports_compact=True
    def __init__(self,air,seat):
        self.air=air
        self.seat=seat
    def send(self,frame):
        self.air.send(self.seat,frame)
    def close(self):
        pass

class FaultAir:
    def __init__(self,seed,root,compact=True):
        self.rng=random.Random(seed)
        self.now=1700000000.
        self.root=root
        self.compact=compact
        self.loss=(0.,0.)
        self.ack_loss=0.
        self.dup=0.
        self.delay=0
        self.block_until=[0.,0.]
        self.queue=[]
        self.serial=0
        self.stats=Counter()
        self.nodes=[None,None]
        self.protocol_errors=[]
    def send(self,seat,frame):
        p=decode(frame)
        self.stats['frames']+=1
        self.stats['bytes']+=len(frame)
        self.stats[p.kind.name]+=1
        if isinstance(p,CompactFrame): self.stats['compact']+=1
        if self.now<self.block_until[seat] or self.rng.random()<max(self.loss[seat],self.ack_loss if p.kind==Kind.ACK else 0):
            self.stats['dropped']+=1
            return
        copies=2 if self.rng.random()<self.dup else 1
        self.stats['duplicates']+=copies-1
        for _ in range(copies):
            self.serial+=1
            heapq.heappush(self.queue,(self.now+self.rng.randint(0,self.delay),self.serial,1-seat,frame))
    def open(self,seat):
        radio=Radio(self,seat)
        e=ArcadeService(('N0AAA','N0BBB')[seat],radio,SessionStore(self.root/f'{seat}.db'),compact_turns=self.compact)
        # Use production retry tick, but drive time and delivery deterministically.
        e._stop.set();e._worker.join(2)
        assert not e._worker.is_alive()
        e.subscribe(lambda event: self.protocol_errors.append(str(event.data)) if event.name=='protocol_error' else None)
        self.nodes[seat]=e
        return e
    def restart(self,seat):
        self.nodes[seat].close()
        self.open(seat)
        self.stats['restarts']+=1
    def tick(self,seconds=2):
        self.now+=seconds
        while self.queue and self.queue[0][0]<=self.now:
            _,_,seat,frame=heapq.heappop(self.queue)
            self.nodes[seat].receive_frame(frame)
        for e in self.nodes:e._retry_game_packets()
    def until(self,predicate,limit=3600):
        deadline=self.now+limit
        while self.now<deadline:
            if predicate():return True
            self.tick()
        return predicate()
    def close(self):
        for e in self.nodes:
            if e:e.close()

def action_for(game,state,rng):
    if game=='nim':return bytes((rng.choice([i for i,p in enumerate(state['piles']) if p]),1))
    if game=='tic-tac-toe':return bytes((rng.choice([i for i,c in enumerate(state['board']) if c==' ']),))
    if game=='connect-four':return bytes((rng.choice([i for i,c in enumerate(state['board'][:7]) if c==' ']),))
    raise AssertionError(game)

PROFILES={
    'clean':(0,0,0,0,0),
    'loss30':(.30,.30,0,.15,8),
    'loss60':(.60,.60,0,.25,18),
    'asymmetric':(.10,.70,.30,.20,12),
    'ack_loss':(.10,.10,.85,.25,10),
    'outage_restart':(.20,.20,.20,.20,12),
}

def play(root,seed,profile,game,compact=True):
    air=FaultAir(seed,root,compact)
    with patch('time.time',lambda:air.now):
        try:
            host,guest=air.open(0),air.open(1)
            sid=host.create_game(game,guest.callsign)
            assert air.until(lambda:sid in guest._sessions,30)
            guest.accept_invite(sid)
            if game=='nim': 
                assert air.until(lambda:guest.callsign in host._sessions[sid]['players'],30)
                if host._sessions[sid]['status']=='lobby':host.start_game(sid)
            assert air.until(lambda:all(e._sessions[sid]['status']=='active' for e in air.nodes),60)
            def settled():
                a,b=[e._sessions[sid] for e in air.nodes]
                return (a['revision']==b['revision'] and a['state']==b['state']
                        and a['status']==b['status'] and b['pending_action'] is None)
            air.loss=PROFILES[profile][:2]
            air.ack_loss,air.dup,air.delay=PROFILES[profile][2:]
            moves=0;max_wait=0
            rng=random.Random(seed+999)
            while air.nodes[0]._sessions[sid]['status']=='active':
                host,guest=air.nodes
                row=host._sessions[sid]
                g=host.registry.by_id(row['game_id'])
                state=g.decode_state(row['state'])
                players=tuple(row['players'])
                actor=g.current_player(state,players)
                seat=players.index(actor)
                expected=g.encode_state(g.apply_action(state,players,actor,action:=action_for(game,state,rng)))
                target=row['revision']+1
                start=air.now
                if profile=='outage_restart' and moves in (1,4):
                    air.block_until[seat]=air.now+180
                air.nodes[seat].legal_action(sid,action)
                if profile=='outage_restart' and moves in (1,4):
                    air.restart(seat)
                    air.restart(1-seat)
                ok=air.until(lambda:settled() and air.nodes[0]._sessions[sid]['revision']==target)
                if not ok:
                    # A finite retry budget must stop, not radiate forever.
                    # Explicitly retry the same durable pending move only.
                    host,guest=air.nodes
                    pending=guest._sessions[sid]['pending_action']
                    assert pending is not None and guest.store.failed_outgoing(session=sid), (seed,profile,game,moves)
                    assert 'unconfirmed' in guest.session(sid)['error'].lower()
                    air.stats['manual_recoveries']+=1
                    guest.resend_pending_action(sid)
                    ok=air.until(lambda:settled() and air.nodes[0]._sessions[sid]['revision']==target)
                assert ok, (seed,profile,game,moves,[{k:r[k] for k in ('revision','status','pending_action','error')} for r in [e._sessions[sid] for e in air.nodes]],dict(air.stats))
                assert air.nodes[0]._sessions[sid]['state']==expected
                max_wait=max(max_wait,air.now-start);moves+=1
                assert moves<=42
            # Heal link, allow old ACKs and retries to drain without user action.
            air.loss=(0,0);air.ack_loss=0;air.dup=0;air.delay=0
            assert air.until(lambda:not any(e.store.has_arcade_outgoing() for e in air.nodes),3600)
            assert settled()
            assert not any(e.store.failed_outgoing(session=sid) for e in air.nodes)
            air.stats['moves']=moves;air.stats['max_wait']=int(max_wait)
            return dict(air.stats)
        finally:air.close()

@pytest.mark.parametrize('profile',list(PROFILES))
@pytest.mark.parametrize('game',['tic-tac-toe','nim','connect-four'])
@pytest.mark.parametrize('compact',[True,False])
def test_complete_games(tmp_path,profile,game,compact):
    play(tmp_path,73,profile,game,compact)

if __name__=='__main__':
    import argparse,json,tempfile
    p=argparse.ArgumentParser();p.add_argument('--seeds',type=int,default=20);args=p.parse_args()
    totals={};failures=[]
    with tempfile.TemporaryDirectory() as td:
        for profile in PROFILES:
            aggregate=Counter()
            for seed in range(args.seeds):
                for game in ('tic-tac-toe','nim','connect-four'):
                    root=Path(td)/f'{profile}-{seed}-{game}';root.mkdir()
                    try:
                        result=play(root,seed,profile,game,compact=seed%2==0)
                        aggregate['games']+=1
                        wait=result.pop('max_wait');aggregate['max_wait']=max(aggregate['max_wait'],wait)
                        aggregate.update(result)
                    except Exception as e:
                        failures.append((profile,seed,game,repr(e)));print('FAIL',failures[-1],flush=True)
            totals[profile]=dict(aggregate);print(profile,json.dumps(totals[profile]),flush=True)
    print(json.dumps(dict(totals=totals,failures=failures)),flush=True)
    raise SystemExit(bool(failures))
