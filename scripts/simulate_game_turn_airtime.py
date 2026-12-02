#!/usr/bin/env python3
"""Off-air, deterministic multi-station game traces; no radio/modem access."""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
import tempfile
from unittest.mock import patch

from radio_arcade.games import poker_tournament as bet
from radio_arcade.ragtime_short import compact_game_packet
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind, Packet, decode

class SimulatedAir:
    def __init__(self):
        self.radios = []
        self.sent = []

    def station(self):
        parent = self
        class Radio:
            cwid_active = True
            supports_compact = False
            on_frame = None
            def __init__(self):
                self.inbox = []
                parent.radios.append(self)
            def send(self, frame):
                packet = decode(frame)
                assert isinstance(packet, Packet)
                compact = compact_game_packet(packet)
                parent.sent.append((packet, bytes(frame), compact if compact is not None else bytes(frame)))
                for radio in parent.radios:
                    if radio is not self:
                        radio.inbox.append(bytes(frame))
            def pump(self):
                while self.inbox:
                    self.on_frame(self.inbox.pop(0))
            def close(self): pass
        return Radio()

    def pump(self):
        for _ in range(16):
            if all(not x.inbox for x in self.radios):
                return
            for radio in self.radios:
                radio.pump()
        raise AssertionError("mock radio never became idle")

def next_action(kind, state, i):
    if kind == "uno":
        from radio_arcade.games.table_games import UnoGame
        game = UnoGame()
        choices = [c for c in state["hands"][state["turn"]] if game.legal(state,c)]
        if not choices:
            return b"\xff"
        card=min(choices,key=lambda c:(c>=52,c))
        if card >= 52:
            suits=Counter(c//13 for c in state["hands"][state["turn"]] if c<52)
            return bytes([card,suits.most_common(1)[0][0] if suits else 0])
        return bytes([card])
    if kind in ("holdem","omaha","draw"):
        phase = state["phase"]
        if phase == "between":
            return bytes([bet.NEXT])
        if phase == "draw":
            return bytes([0 if i%3 else 3])
        owed=max(state["committed"])-state["committed"][state["turn"]]
        if owed:
            return bytes([bet.CHECK_CALL])
        if i%7==0 and phase=="prebet" and any(x["action"]==[bet.BET10] for x in bet.choices(state)):
            return bytes([bet.BET10])
        return bytes([bet.CHECK_CALL])
    if kind=="world-conquest":
        from radio_arcade.games.world_geo import TERRITORIES
        seat=state["turn"]
        if state["phase"]=="reinforce":
            ids=[i for i,o in enumerate(state["owner"]) if o==seat and
                 any(state["owner"][j]!=seat for j in TERRITORIES[i].adjacent)]
            return bytes([0x10,max(ids,key=lambda j:state["armies"][j])])
        if state["phase"]=="attack":
            if i%4==1:
                for src,o in enumerate(state["owner"]):
                    if o!=seat or state["armies"][src]<2: continue
                    for tgt in TERRITORIES[src].adjacent:
                        if state["owner"][tgt]!=seat:
                            return bytes([0x20,src,tgt,3,0])
            return b"\x30"
        if state["phase"]=="fortify":
            return b"\x41"
    raise ValueError("unable to choose action")

def scenario(kind, seats=2, *, limit=120):
    with ExitStack() as cleanup:
        temp=Path(cleanup.enter_context(tempfile.TemporaryDirectory()))
        air=SimulatedAir()
        nodes=[]
        for index in range(seats):
            node=ArcadeService(f"N0{index}AA", air.station(),SessionStore(temp/f"{index}.sqlite3"))
            cleanup.callback(node.close)
            nodes.append(node)
        host=nodes[0]
        opts={"variant":kind,"hands":5} if kind in ("holdem","omaha","draw") else None
        key="poker" if opts else kind
        if seats==2:
            sid=host.create_game(key,peer=nodes[1].callsign,options=opts)
            air.pump()
            nodes[1].accept_invite(sid)
            air.pump()
            if host.session(sid)["status"]=="lobby":
                host.start_game(sid);air.pump()
        else:
            sid=host.create_game(key,hosted=True)
            air.pump()
            for guest in nodes[1:]:
                guest.join_game(sid);air.pump()
            host.start_game(sid);air.pump()
        opening=[e for e in air.sent if e[0].kind==Kind.START]
        initial_size=len(host.session(sid)["state"])
        air.sent.clear()
        moves=[]
        for i in range(limit):
            state=host.session(sid)
            if state["status"]=="finished":break
            name=state["current_player"]
            actor=next(node for node in nodes if node.callsign==name)
            game=actor.registry.by_id(state["game_id"])
            action=next_action(kind,game.decode_state(state["state"]),i)
            before=len(air.sent)
            actor.legal_action(sid,action);air.pump()
            after=host.session(sid)
            assert after["revision"]==state["revision"]+1
            assert all(node.session(sid)["state"]==after["state"] for node in nodes)
            packets=air.sent[before:]
            assert not any(x[0].kind in (Kind.SNAPSHOT,Kind.START) for x in packets)
            moves.append({"actor":name,"action":action.hex(),"description":game.describe_action(action),
                          "packets":packets})
        return {"game":kind,"stations":seats,"initial":initial_size,
                "opening":[len(x[2]) for x in opening],
                "moves":moves,"finished":host.session(sid)["status"]=="finished"}

def report(rows,rate=300,think=20):
    print("OFF-AIR SIMULATION — no hardware TX")
    print(f"Assumed application bitrate: {rate:g} effective bits/s. Think gap: {think:g} seconds/decision.")
    print("All times exclude Ragtime/Data2G framing, FEC, preambles, scheduling, retries and airtime quota.")
    print("Short-wire lengths assume Ragtime broadcast-mode compact packets are permitted by its room budget.")
    for row in rows:
        moves=row["moves"]
        packets=[part for move in moves for part in move["packets"]]
        sizes=[len(p[2]) for p in packets]
        full=[len(p[1]) for p in packets]
        print(f"\n{row['game']} / {row['stations']} stations: {len(moves)} committed decisions "
              + ("(finished)" if row["finished"] else "(truncated)"))
        print(f"  opening: initial state {row['initial']} B; START packets {row['opening']}")
        print(f"  interactive: {len(sizes)} bursts, {sum(sizes)} B short vs {sum(full)} B canonical; "
              f"maximum {max(sizes,default=0)} B/burst")
        print(f"  payload-only time: cumulative {sum(sizes)*8/rate:.1f}s, "
              f"maximum individual burst {max(sizes,default=0)*8/rate:.2f}s; "
              f"modelled decision gaps {max(0,len(moves)-1)*think:.0f}s")
        for i,move in enumerate(moves[:7]):
            labels=" + ".join(f"{p[0].kind.name}:{len(p[2])}" for p in move["packets"])
            print(f"  t+{i*think:4.0f}s {move['actor']} {move['description'][:29]:29s} {labels}")
        if len(moves)>7:print(f"  ... {len(moves)-7} additional separate committed moves")
    return rows

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--effective-bps",type=float,default=300)
    parser.add_argument("--think-seconds",type=float,default=20)
    parser.add_argument("--max-actions",type=int,default=120)
    args=parser.parse_args()
    if args.effective_bps<=0 or args.think_seconds<0 or not 1<=args.max_actions<=1000:
        parser.error("invalid rate, think time or action count")
    rows=[]
    for kind,n in (("holdem",2),("omaha",2),("draw",2),("uno",2),("uno",4),("world-conquest",2)):
        with patch("radio_arcade.games.world_conquest.randbits",return_value=42):
            rows.append(scenario(kind,n,limit=args.max_actions))
    report(rows,args.effective_bps,args.think_seconds)

if __name__=="__main__":main()
