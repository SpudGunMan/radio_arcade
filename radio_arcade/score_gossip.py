"""Local Arcade Points and tiny untrusted word-of-mouth score announcements.

Protocol v1: version:u8, origin-length:u8 (zero means sender),
origin ASCII, count:u8, repeated (game-id:u8, cumulative-points:u24).
Gossip v2 retains v1's byte size but contains best-run scores (0–1000),
not cumulative career XP. v3 appends the packet sender's own solo-game
personal bests as a rotating, compact annex on the sender's own-origin
postcards. Third-party rumors rotate in the normal score section with their
original callsigns; old v1/v2 packets remain decodable.
Gossip is a *claim*, not a signed/verified leaderboard. Never transmit session
identities, opponents, personal history or unbounded text in gossip.
"""
from __future__ import annotations

MAX_POINTS = 0xFFFFFF
MAX_ITEMS = 4
# Leave 40 bytes for the full v6 packet header, callsigns and future framing.
# Today's one-player games all fit; if more are added, rotate chunks without
# silently dropping games or allocating extra RF packets.
MAX_GOSSIP_PAYLOAD = 200


def arcade_awards(session: dict) -> dict[str, int]:
    """Unified per-finished-game points: win 1000, draw 400, loss 100.

    Do not invent rankings from game-specific raw point scales. Local practice
    does not advertise scores; callers decide whether to persist.
    """
    view = session.get("view") or {}
    players = session.get("players") or []
    if session.get("status") != "finished" or not view or not players:
        return {}
    winner = view.get("winner")
    winners = set(view.get("winners") or ([winner] if winner else []))
    forfeited = session.get("forfeited_by")
    if forfeited in players:
        winners = set(players) - {forfeited}
    if view.get("kind") == "signal-siege":
        winners = set(players) if view.get("result") == "victory" else set()
        return {player: (1000 if player in winners else 100) for player in players}
    return {player: (1000 if player in winners else 100 if winners else 400)
            for player in players}


# Difficulty-independent, public, deterministic scoring. Neither local wall
# clock time nor an RF connection's latency changes the score.
PACE_TARGETS={1:5,2:16,3:10,4:12,5:16,12:50,13:55,14:24,
              15:40,16:16,17:12,18:40}


def arcade_performance(session: dict) -> dict[str, dict]:
    """Best single-match score, in common 0–1,000 Arcade Points units.

    Winner bonus is substantial; repeat wins are judged by completed rounds
    and by real final-state objectives, not by how many games were farmed.
    Unknown games receive a transparent baseline technique score rather than
    inventing objectives. Practice is local-only and not advertised by RF.
    """
    view=session.get("view") or {}
    players=session.get("players") or []
    if session.get("status")!="finished" or not view or not players:return {}
    winner=view.get("winner")
    winners=set(view.get("winners") or ([winner] if winner else []))
    forfeited=session.get("forfeited_by")
    if forfeited in players:winners=set(players)-{forfeited}
    if view.get("kind")=="signal-siege":
        winners=set(players) if view.get("result")=="victory" else set()
    actions=max(0,int(session.get("revision") or 0))
    rounds=max(1,int(view.get("round") or 1)) if view.get("kind")=="world-conquest" else 0
    # World Conquest has multiple incremental actions in a single turn. Count
    # rounds AND effective commitments, so sending 100 small reinforcements
    # cannot masquerade as a one-turn speed record. Eight actions ~ one round.
    turns=max(rounds,(actions+7)//8,1) if rounds else max(1,actions)
    target=PACE_TARGETS.get(session.get("game_id"),12)
    # Strictly decreasing reward for additional completed turns/rounds.
    pace=round(250*target/(target+turns))
    entry={}
    raw_scores=view.get("scores") or {}
    for player in players:
        status="win" if player in winners else "loss" if winners else "draw"
        base={"win":500,"draw":240,"loss":80}[status]
        if forfeited==player:base=0
        technique=100  # baseline when the game exposes no meaningful objectives
        descriptor="completed game"
        if view.get("kind")=="world-conquest":
            item=next((row for row in raw_scores if row["name"]==player),None)
            if item:
                territories=int(item["regions"])
                armies=int(item["armies"])
                continents=sum(all(reg["owner"]==players.index(player) for reg in view["regions"]
                                   if reg["continent"]==c) for c in range(6))
                # Territory domination plus preserved army strength. Better
                # results can be earned without stalling a match indefinitely.
                technique=round(250*(.55*territories/42+.25*continents/6+
                                      .20*armies/(armies+40)))
                descriptor=f"{territories}/42 regions, {armies} armies, {continents} continents"
        elif isinstance(raw_scores,dict) and player in raw_scores:
            try:
                earned=max(0,float(raw_scores[player]))
                opponents=[max(0,float(score)) for call,score in raw_scores.items() if call!=player]
                total=earned+sum(opponents)
                technique=round(250*earned/total) if total>0 else 100
                descriptor=f"{earned:g} game points"
            except (ValueError,TypeError):pass
        elif view.get("kind")=="scorched-earth" and view.get("tanks"):
            tank=next((row for row in view["tanks"] if row.get("player")==player),None)
            if tank:
                hp=max(0,int(tank.get("hp",0)))
                technique=round(250*hp/(hp+100))
                descriptor=f"{hp} HP remaining"
        # A loss cannot score more than a win just by producing a high
        # in-game total; draws also remain distinct from victories.
        speed=pace if status=="win" else pace//2 if status=="draw" else 0
        skill=technique if status=="win" else technique//2 if status=="draw" else technique//4
        score=min(1000,base+speed+skill)
        entry[player]={"score":score,"result":status,"turns":turns,
                       "actions":actions,"rounds":rounds,
                       "pace":speed,"technique":skill,"outcome":base,
                       "detail":descriptor,"game_id":session.get("game_id"),
                       "solo":len(players)==1}
    return entry


def _append_score_entries(payload: bytearray, entries: list[tuple[int,int]], *,
                          version: int) -> None:
    """Shared validation for both subjects in a bundled score postcard."""
    seen=set()
    for game_id, score in entries:
        if (type(game_id) is not int or not 1 <= game_id <= 254 or game_id in seen
                or type(score) is not int or not 1 <= score <=
                (1000 if version == 2 else MAX_POINTS)):
            raise ValueError("invalid or duplicate gossip entry")
        seen.add(game_id)
        payload.append(game_id)
        payload.extend(score.to_bytes(3,"big"))


def encode_gossip(origin: str, sender: str, entries: list[tuple[int,int]], *,
                  version: int=1, solo_entries: list[tuple[int,int]] | None=None) -> bytes:
    """v3 carries unrelated gossip plus *sender-owned* solo bests in one packet.

    v3: [3, main_score_version(1/2), origin_length, origin?, main_count,
         (game,u24)*main_count, solo_count, (game,u24)*solo_count].
    The solo section is always attributed to the outer RF sender, never the
    relayed origin. Without solo scores, emit the exact v1/v2 wire format.
    """
    from .service import station_name
    origin, sender=station_name(origin),station_name(sender)
    solo=list(solo_entries or ())
    name=b"" if origin==sender else origin.encode("ascii")
    limit=4 if not name else 3
    if version not in (1,2) or len(entries)>limit or (not entries and not solo):
        raise ValueError("invalid gossip version, count, or empty postcard")
    if len(solo)>255:
        raise ValueError("too many solo scores for one postcard")
    if solo and origin==sender and set(g for g,_ in entries)&set(g for g,_ in solo):
        raise ValueError("solo games must not be duplicated in the main section")
    payload=bytearray((3,version,len(name))) if solo else bytearray((version,len(name)))
    payload.extend(name)
    payload.append(len(entries))
    _append_score_entries(payload,entries,version=version)
    if solo:
        payload.append(len(solo))
        _append_score_entries(payload,solo,version=2)
        if len(payload)>MAX_GOSSIP_PAYLOAD:
            raise ValueError("gossip exceeds bounded packet payload")
    return bytes(payload)


def decode_gossip(data: bytes, sender: str, *, include_version=False,
                  include_solo=False) -> tuple:
    from .service import station_name
    if type(data) is not bytes or len(data)<3 or data[0] not in (1,2,3):
        raise ValueError("invalid gossip version or length")
    bundled=data[0]==3
    if bundled:
        if len(data)<6 or data[1] not in (1,2):
            raise ValueError("invalid bundled score format")
        main_version=data[1]
        position=2
        if len(data)>MAX_GOSSIP_PAYLOAD:
            raise ValueError("gossip exceeds bounded packet payload")
    else:
        main_version=data[0]
        position=1
    n=data[position]
    if n>15 or len(data)<position+2+n:
        raise ValueError("truncated gossip origin")
    try:
        origin=station_name(data[position+1:position+1+n].decode("ascii")) if n else station_name(sender)
    except (UnicodeError,ValueError) as exc:
        raise ValueError("invalid gossip origin") from exc
    position+=1+n
    count=data[position]
    position+=1
    if count>(3 if n else 4) or (not bundled and count==0):
        raise ValueError("invalid gossip count")
    if len(data)<position+4*count+(1 if bundled else 0):
        raise ValueError("truncated gossip scores")
    entries=[]
    seen=set()
    for _ in range(count):
        game_id=data[position]
        score=int.from_bytes(data[position+1:position+4],"big")
        if (not 1<=game_id<=254 or game_id in seen or
                not 1<=score<=(1000 if main_version==2 else MAX_POINTS)):
            raise ValueError("invalid gossip score")
        seen.add(game_id)
        entries.append((game_id,score))
        position+=4
    solos=[]
    if bundled:
        solo_count=data[position]
        position+=1
        if not solo_count or len(data)!=position+solo_count*4:
            raise ValueError("invalid solo count or postcard length")
        seen_solo=set()
        for _ in range(solo_count):
            game_id=data[position]
            score=int.from_bytes(data[position+1:position+4],"big")
            if not 1<=game_id<=254 or game_id in seen_solo or not 1<=score<=1000:
                raise ValueError("invalid solo best-run score")
            seen_solo.add(game_id)
            solos.append((game_id,score))
            position+=4
        if origin==station_name(sender) and seen&seen_solo:
            raise ValueError("duplicate score subjects in bundled postcard")
    elif position!=len(data):
        raise ValueError("invalid gossip packet length")
    if include_solo:
        return (origin,entries,main_version,solos) if include_version else (origin,entries,solos)
    return (origin,entries,main_version) if include_version else (origin,entries)


class PassiveScoreWitness:
    """Only local observation of contiguous third-party public game traffic.

    Never creates a session in the player's lobby and cannot transmit, ACK,
    or request recovery. Unknown or missed matches are simply not scored.
    """
    MAX_TRACKED = 32
    TTL_SECONDS = 2*60*60

    def __init__(self, callsign, registry, store, on_change=None):
        from collections import OrderedDict
        from threading import RLock
        self.callsign=callsign
        self.registry=registry
        self.store=store
        self.on_change=on_change
        self.games=OrderedDict()
        self.lock=RLock()

    def receive(self, packet):
        import time
        from .wire import Kind, decode_roster_state, decode_snapshot, decode_action, FORFEIT_ACTION
        if packet.kind not in (Kind.START,Kind.SNAPSHOT,Kind.COMMIT) or packet.source==self.callsign:
            return
        with self.lock:
            now=time.monotonic()
            for key,item in tuple(self.games.items()):
                if now-item["heard_at"]>self.TTL_SECONDS:
                    self.games.pop(key,None)
            sid=f"{packet.session:016X}"
            if packet.kind in (Kind.START,Kind.SNAPSHOT):
                if packet.kind==Kind.START and (packet.sequence or packet.revision):return
                try:
                    if packet.kind==Kind.START:
                        players,state=decode_roster_state(packet.payload)
                        last=None
                    else:
                        players,state,last=decode_snapshot(packet.payload)
                    if not players or packet.source!=players[0] or self.callsign in players:
                        return
                    game=self.registry.by_id(packet.game)
                    if not game.min_players<=len(players)<=game.max_players or len(players)!=len(set(players)):
                        return
                    decoded=game.decode_state(state)
                    if hasattr(game,"validate_roster"):
                        game.validate_roster(decoded,players)
                    finished=bool(decoded.get("finished") or (last and last[1]==FORFEIT_ACTION))
                except (ValueError,IndexError,KeyError,TypeError):
                    return
                self.games[sid]={"game":game,"game_id":packet.game,"players":tuple(players),
                    "coordinator":packet.source,"state":state,"sequence":packet.sequence,
                    "revision":packet.revision,"heard_at":now,"finished":finished}
                self.games.move_to_end(sid)
                while len(self.games)>self.MAX_TRACKED:self.games.popitem(last=False)
                if finished:
                    self._record(sid,decoded,forfeited_by=last[0] if last and last[1]==FORFEIT_ACTION else None)
                return
            saved=self.games.get(sid)
            if not saved or saved["finished"] or packet.game!=saved["game_id"] or packet.source!=saved["coordinator"]:
                return
            if (packet.sequence!=saved["sequence"]+1 or packet.revision!=saved["revision"]+1):
                self.games.pop(sid,None)  # do not score a broken trace
                return
            try:
                actor,action=decode_action(packet.payload)
                if actor not in saved["players"]:
                    return
                if action==FORFEIT_ACTION:
                    decoded=saved["game"].decode_state(saved["state"])
                    saved["finished"]=True
                    self._record(sid,decoded,forfeited_by=actor)
                    return
                game=saved["game"]
                decoded=game.apply_action(game.decode_state(saved["state"]),saved["players"],actor,action)
                encoded=game.encode_state(decoded)
            except (ValueError,IndexError,KeyError,TypeError):
                self.games.pop(sid,None)
                return
            saved.update(state=encoded,sequence=packet.sequence,revision=packet.revision,
                         heard_at=now,finished=bool(decoded.get("finished")))
            self.games.move_to_end(sid)
            if saved["finished"]:
                self._record(sid,decoded)

    def _record(self, sid, decoded, *, forfeited_by=None):
        item=self.games[sid]
        try:
            view=item["game"].view_model(decoded,item["players"])
            result={"status":"finished","view":view,"players":item["players"],
                    "game_id":item["game_id"],"revision":item["revision"],
                    "forfeited_by":forfeited_by}
            inserted=self.store.record_arcade_result(sid,item["game_id"],arcade_awards(result),
                                                     performance=arcade_performance(result))
            if inserted and self.on_change:
                self.on_change(sid)
        except Exception:
            pass  # Unscorable third-party states must not affect live play.
