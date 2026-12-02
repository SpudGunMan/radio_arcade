"""Public, compact heads-up play-chip tournament extension to poker-v1."""
from copy import deepcopy
from hashlib import sha256

LIMITS = {32: 5, 33: 10, 34: 0}
CHECK_CALL, FOLD, BET5, BET10, BET20, ALL_IN, NEXT = range(48, 55)
PHASES = ("prebet", "draw", "postbet", "between", "showdown")
STACK = 100
ANTE = 5
MARKER = 0xA2


def initial(game, old, players, limit):
    if old["n"] != 2 or old["turn"] or old["discard"] or old["finished"]:
        raise ValueError("choose tournament length before the first draw at a two-player table")
    seed = sha256(game.encode_state(old)).digest()[:8]
    s = dict(n=2, limit=limit, seed=seed, hand=0, stacks=[STACK, STACK],
             finished=False, winner=-1)
    deal(s)
    return s


def deal(s):
    s["hand"] += 1
    if s["hand"] > 65535:
        raise ValueError("match hand counter exhausted")
    seed = s["seed"] + s["hand"].to_bytes(2, "little")
    deck = sorted(range(52), key=lambda c: sha256(seed+bytes([c])).digest())
    ante = min(ANTE, *s["stacks"])
    s.update(hands=[deck[:5], deck[5:10]], deck=deck[10:], discard=[],
             phase="prebet", turn=(s["hand"]-1)%2, pot=2*ante, committed=[0,0],
             checked=0, drawn=0, last_winner=-1, last_pot=0, folded=0)
    s["stacks"] = [x-ante for x in s["stacks"]]
    if min(s["stacks"]) == 0:
        s["phase"] = "draw"


def finish_hand(game, s, winner=None, folded=False):
    if winner is None:
        a,b = map(game.rank,s["hands"])
        winner = 0 if a>b else 1 if b>a else -1
    pot=s["pot"]
    if winner < 0:
        # Equal stakes ensure an even pot.
        s["stacks"][0]+=pot//2
        s["stacks"][1]+=pot-pot//2
    else:
        s["stacks"][winner]+=pot
    s.update(last_winner=winner,last_pot=pot,folded=int(folded),pot=0,
             committed=[0,0],checked=0,phase="between",turn=0)
    if min(s["stacks"])==0 or (s["limit"] and s["hand"]>=s["limit"]):
        s["phase"]="showdown"
        s["finished"]=True
        a,b=s["stacks"]
        s["winner"]=0 if a>b else 1 if b>a else -1


def next_phase(game,s):
    s["committed"]=[0,0]
    s["checked"]=0
    s["turn"]=(s["hand"]-1)%2
    if s["phase"]=="prebet":
        s["phase"]="draw"
    else:
        finish_hand(game,s)


def choices(s):
    if s["phase"]=="between":
        return [{"label":"Next hand","action":[NEXT]}]
    if s["phase"] not in ("prebet","postbet"):
        return []
    i=s["turn"];j=1-i
    a,b=s["committed"]
    owed=max(s["committed"])-s["committed"][i]
    cap=min(s["stacks"][i]+s["committed"][i],
            s["stacks"][j]+s["committed"][j])-max(a,b)
    options=[{"label":f"Call {owed}" if owed else "Check","action":[CHECK_CALL]}]
    if owed:
        options.append({"label":"Fold","action":[FOLD]})
    seen=set()
    for code,amount in ((BET5,5),(BET10,10),(BET20,20),(ALL_IN,cap)):
        if cap<=0: break
        increase=min(cap,amount)
        if increase in seen: continue
        seen.add(increase)
        prefix="Raise" if owed else "Bet"
        # A short-stack opponent caps the effective wager; no side pots.
        label=f"{prefix} {increase}"
        if increase==cap: label += " (all-in)"
        options.append({"label":label,"action":[code]})
    return options


def describe(code):
    return {CHECK_CALL:"check/call", FOLD:"fold", BET5:"bet/raise 5",
            BET10:"bet/raise 10", BET20:"bet/raise 20",
            ALL_IN:"effective all-in", NEXT:"next hand"}.get(code)


def apply(game, old, players, actor, action):
    game.check(old,players,actor)
    if len(action)!=1: raise ValueError("invalid tournament action")
    s=deepcopy(old); code=action[0];i=s["turn"];j=1-i
    phase=s["phase"]
    if phase=="between":
        if code!=NEXT: raise ValueError("start the next hand")
        deal(s)
    elif phase=="draw":
        if code>=32 or code.bit_count()>3: raise ValueError("discard at most three cards")
        for k in range(5):
            if code&(1<<k):
                s["discard"].append(s["hands"][i][k])
                s["hands"][i][k]=s["deck"].pop(0)
        s["drawn"]+=1
        if s["drawn"]==1:
            s["turn"]=j
        elif min(s["stacks"])==0:
            finish_hand(game,s)
        else:
            s["phase"]="postbet";s["turn"]=(s["hand"]-1)%2
    elif phase in ("prebet","postbet"):
        if code not in [x["action"][0] for x in choices(s)]:
            raise ValueError("illegal betting action")
        owed=max(s["committed"])-s["committed"][i]
        if code==FOLD:
            finish_hand(game,s,j,True)
        elif code==CHECK_CALL:
            if owed:
                s["stacks"][i]-=owed;s["pot"]+=owed;s["committed"][i]+=owed
                next_phase(game,s)
            elif s["checked"]:
                next_phase(game,s)
            else:
                s["checked"]=1;s["turn"]=j
        else:
            cap=min(s["stacks"][i]+s["committed"][i],
                    s["stacks"][j]+s["committed"][j])-max(s["committed"])
            increase=min(cap,{BET5:5,BET10:10,BET20:20,ALL_IN:cap}[code])
            amount=owed+increase
            s["stacks"][i]-=amount;s["pot"]+=amount;s["committed"][i]+=amount
            s["checked"]=0;s["turn"]=j
    else:
        raise ValueError("match is over")
    return s


def encode(s):
    # Public fields, no concealment. 25-byte header + 52 explicit card IDs.
    return bytes([MARKER,s["limit"],PHASES.index(s["phase"]),s["turn"]])+s["hand"].to_bytes(2,"little")+s["seed"]+bytes([
        *s["stacks"],s["pot"],*s["committed"],s["checked"],s["drawn"],
        s["last_winner"]+1,s["last_pot"],s["folded"],len(s["discard"]),
        *(c for h in s["hands"] for c in h),*s["discard"],*s["deck"]])


def decode(b):
    if len(b)!=77 or b[0]!=MARKER or b[1] not in (0,5,10) or b[2]>=len(PHASES) or b[3]>1 or sorted(b[25:])!=list(range(52)):
        raise ValueError("invalid poker tournament state")
    limit,phase,turn=b[1],PHASES[b[2]],b[3]
    hand=int.from_bytes(b[4:6],"little")
    a,c,pot,ca,cb,checked,drawn,last,lastpot,folded,d=b[14:25]
    if (not hand or (limit and hand>limit) or a+c+pot!=2*STACK or ca+cb>pot
            or checked>1 or drawn>2 or last>2 or lastpot>2*STACK or folded>1 or d>3*drawn
            or (phase in ("between","showdown") and (pot or ca or cb))
            or (phase in ("prebet","draw","postbet") and (last or lastpot or folded))
            or (phase=="prebet" and drawn!=0) or (phase=="draw" and drawn>=2)
            or (phase=="postbet" and drawn!=2)
            or (phase in ("prebet","postbet") and abs(ca-cb)>[a,c][turn])
            or (phase=="between" and (min(a,c)==0 or (limit and hand>=limit)))
            or (phase=="showdown" and min(a,c)>0 and not (limit and hand==limit))):
        raise ValueError("invalid poker tournament counters")
    finished=phase=="showdown"
    winner=(0 if a>c else 1 if c>a else -1) if finished else -1
    return dict(n=2,limit=limit,seed=b[6:14],hand=hand,stacks=[a,c],pot=pot,
                committed=[ca,cb],checked=checked,drawn=drawn,last_winner=last-1,
                last_pot=lastpot,folded=folded,phase=phase,turn=turn,
                hands=[list(b[25:30]),list(b[30:35])],discard=list(b[35:35+d]),
                deck=list(b[35+d:]),finished=finished,winner=winner)
