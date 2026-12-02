"""World Conquest: compact, open-information, deterministic territory strategy.

No geographic assets, territory names, or adjacency lists travel on air.
All dice are generated from the synchronized state: opponents never supply a
result. This initial ruleset omits cards/trade-ins and hidden information.
"""
from __future__ import annotations
from copy import deepcopy
from random import Random
from secrets import randbits

from .world_geo import TERRITORIES, CONTINENTS, region_polygons, region_polygon_parts

VERSION = 2
CLASSIC_VERSION = 3  # opt-in; v1/v2 RF replays retain their exact rules
LEGACY_VERSION = 1
TRADE_CARDS = 0x13

# v2 adds individual reinforcement commits and one-dice-round battles.
PLACE_REGION = 0x12
ROLL_ONCE = 0x21
NEUTRAL = 6
PHASES = ("reinforce", "attack", "fortify", "finished")
MAX_ARMIES = 65535

def _step(state):
    """xorshift32; all peers advance exactly the same state."""
    x = state["rng"] or 0x6D2B79F5
    x ^= (x << 13) & 0xffffffff
    x ^= x >> 17
    x ^= (x << 5) & 0xffffffff
    state["rng"] = x & 0xffffffff
    return state["rng"]

def _die(state):
    return 1 + _step(state) % 6

def _bonus(owner, seat):
    owned = sum(o == seat for o in owner)
    if not owned:
        return 0
    value = max(3, owned // 3)
    for continent, (_, bonus) in enumerate(CONTINENTS):
        group = (i for i,t in enumerate(TERRITORIES) if t.continent == continent)
        if all(owner[i] == seat for i in group):
            value += bonus
    return value

def _owned_path(owner, seat, start, end):
    seen = {start}
    pending = [start]
    while pending:
        i = pending.pop()
        if i == end:
            return True
        for j in TERRITORIES[i].adjacent:
            if j not in seen and owner[j] == seat:
                seen.add(j); pending.append(j)
    return False

def _risk_deck(seed):
    """The full 42 territory cards plus two wilds, reproducible by every peer."""
    cards=list(range(44))
    Random(seed ^ 0xA712F6B3).shuffle(cards)
    return cards


def _trade_value(number):
    return (4,6,8,10,12)[number] if number < 5 else 15 + 5*(number-5)


def _valid_set(cards):
    if len(set(cards)) != 3 or any(not 0 <= c < 44 for c in cards):
        return False
    types=[c % 3 for c in cards if c < 42]
    return len(set(types)) <= 1 or len(set(types)) == len(types)


def valid_card_sets(mask):
    """Available legal three-card trades; one tiny 4-byte RF action per set."""
    from itertools import combinations
    held=[card for card in range(44) if mask & (1 << card)]
    return [cards for cards in combinations(held,3) if _valid_set(cards)]


def _draw_card(state, seat):
    deck=_risk_deck(state["card_seed"])
    held=0
    for hand in state["hands"]:held |= hand
    for offset in range(44):
        index=(state["deck_index"]+offset)%44
        card=deck[index]
        if not held & (1 << card):
            state["hands"][seat] |= 1 << card
            state["deck_index"]=(index+1)%44
            return card
    raise ValueError("Risk card deck exhausted")


def _varint(value):
    if not 0 <= value <= MAX_ARMIES:
        raise ValueError("army count out of bounds")
    encoded = bytearray()
    while value >= 128:
        encoded.append((value & 127) | 128); value >>= 7
    encoded.append(value)
    return encoded

def _read_varint(data, offset):
    result = 0
    for shift in (0,7,14):
        if offset >= len(data):
            raise ValueError("truncated army extension")
        b = data[offset]; offset += 1
        result |= (b & 127) << shift
        if not b & 128:
            if result > MAX_ARMIES - 31:
                raise ValueError("army extension too large")
            return result,offset
    raise ValueError("overlong army extension")

class WorldConquestGame:
    api_version = 1
    game_id = 17
    key = "world-conquest"
    name = "World Conquest"
    min_players = 2
    max_players = 6
    ui_clients = ("desktop", "tui", "web")

    @staticmethod
    def _check_roster(players):
        if not 2 <= len(players) <= 6 or len(set(players)) != len(players):
            raise ValueError("World Conquest requires 2-6 different stations")

    def new_state(self, players):
        self._check_roster(players)
        return self.initial_from_rng(players, randbits(32) or 1)

    def initial_from_rng(self, players, seed, *, rules="quick"):

        """Reconstruct the original initial map from its public 32-bit RNG seed."""
        self._check_roster(players)
        if type(seed) is not int or not 1 <= seed < (1 << 32):
            raise ValueError("invalid World Conquest initial map seed")
        if rules not in ("quick", "classic"):
            raise ValueError("unknown World Conquest ruleset")
        rng = Random(seed)
        order = list(range(42)); rng.shuffle(order)
        n = len(players)
        owner = [NEUTRAL] * 42
        allotment = 14 if n == 2 else 42 // n
        for idx, territory in enumerate(order[:allotment*n] if rules == "quick" else order):
            owner[territory] = idx % n if n != 2 or idx < 28 else NEUTRAL
        if rules == "classic":
            # Classic-sized armies, seeded placement. This eliminates 70+
            # setup RF moves, but preserves the traditional troop budgets.
            supply = {2:40,3:35,4:30,5:25,6:20}[n]
            armies=[1]*42
            for seat in range(n):
                owned=[i for i,o in enumerate(owner) if o==seat]
                for _ in range(supply-len(owned)):
                    armies[rng.choice(owned)] += 1
            if n==2:
                neutrals=[i for i,o in enumerate(owner) if o==NEUTRAL]
                for _ in range(40-len(neutrals)):
                    armies[rng.choice(neutrals)] += 1
        else:
            armies=[2 if o==NEUTRAL else 3 for o in owner]
        state={"version": CLASSIC_VERSION if rules=="classic" else VERSION,
               "n": n, "owner": owner, "armies": armies, "turn": 0,
               "phase": "reinforce", "remaining": _bonus(owner,0),
               "rng": seed, "round": 1, "finished": False, "winner": -1}
        if rules=="classic":
            state.update(hands=[0]*n, card_seed=seed, deck_index=0,
                         trades=0, captured=False)
        return state

    def validate_roster(self, state, players):
        self._check_roster(players)
        if state["n"] != len(players):
            raise ValueError("incompatible World Conquest roster")

    def current_player(self, state, players):
        self.validate_roster(state, players)
        return None if state["finished"] else players[state["turn"]]

    def _next(self, s):
        n = s["n"]
        for delta in range(1,n+1):
            seat = (s["turn"]+delta)%n
            if seat == 0:
                s["round"] = (s["round"] + 1) & 0xffff
            if seat in s["owner"]:
                s["turn"] = seat
                s["phase"] = "reinforce"
                s["remaining"] = _bonus(s["owner"], seat)
                return
        raise ValueError("no active players")

    @staticmethod
    def _capture(s, source, target, occupy):
        available = s["armies"][source] - 1
        if not 1 <= occupy <= available:
            raise ValueError("illegal occupation")
        s["owner"][target] = s["turn"]
        s["armies"][target] = occupy
        s["armies"][source] -= occupy
        if s.get("version",1)>=CLASSIC_VERSION:
            s["captured"]=True
            # Eliminating a station transfers its publicly observable cards.
            # Nobody has to transmit additional hand data on the radio.
            for enemy in range(s["n"]):
                if enemy!=s["turn"] and enemy not in s["owner"]:
                    s["hands"][s["turn"]] |= s["hands"][enemy]
                    s["hands"][enemy]=0
        if (all(owner == s["turn"] for owner in s["owner"]) or
            (s.get("version",1)>=CLASSIC_VERSION and s["n"]==2 and
             not any(o in (1-s["turn"],) for o in s["owner"]))):
            s["phase"] = "finished"; s["finished"] = True
            s["winner"] = s["turn"]; s["remaining"] = 0

    def apply_action(self, state, players, actor, action, *, _dice_observer=None):
        if actor != self.current_player(state, players):
            raise ValueError("not your turn")
        if not isinstance(action, bytes) or not action:
            raise ValueError("missing action")
        s = deepcopy(state)
        seat = s["turn"]
        op = action[0]
        if s["phase"] == "reinforce":
            if s.get("version",1)>=CLASSIC_VERSION and op==TRADE_CARDS and len(action)==4:
                cards=tuple(action[1:])
                mask=s["hands"][seat]
                if not _valid_set(cards) or any(not mask & (1<<c) for c in cards):
                    raise ValueError("not a held matching Risk card set")
                for card in cards:s["hands"][seat] &= ~(1<<card)
                value=_trade_value(s["trades"])
                if s["remaining"]+value>255:
                    raise ValueError("reinforcement reserve overflow")
                s["remaining"]+=value
                s["trades"]+=1
                # Exactly one territory bonus (+2), if any traded card is owned.
                extra=next((c for c in cards if c<42 and s["owner"][c]==seat),None)
                if extra is not None:
                    if s["armies"][extra]>MAX_ARMIES-2:
                        raise ValueError("territory card bonus exceeds army cap")
                    s["armies"][extra]+=2
                return s
            if (s.get("version",1)>=CLASSIC_VERSION and
                    s["hands"][seat].bit_count()>=5):
                raise ValueError("trade Risk cards before reinforcing with five or more")
            if op == 0x10 and len(action) == 2:
                territory = action[1]
                if territory >= 42 or s["owner"][territory] != seat:
                    raise ValueError("not an owned territory")
                if s["armies"][territory] + s["remaining"] > MAX_ARMIES:
                    raise ValueError("army limit")
                s["armies"][territory] += s["remaining"]
            elif op == 0x11 and len(action) >= 3 and (len(action)-1)%2 == 0:
                amount = 0
                seen = set()
                for i in range(1,len(action),2):
                    t,qty=action[i:i+2]
                    if t >= 42 or t in seen or s["owner"][t] != seat or qty == 0:
                        raise ValueError("invalid reinforcement allocation")
                    if s["armies"][t]+qty > MAX_ARMIES:
                        raise ValueError("army limit")
                    seen.add(t); amount += qty
                if amount != s["remaining"]:
                    raise ValueError("must allocate all reinforcements")
                for i in range(1,len(action),2):
                    t,qty=action[i:i+2]; s["armies"][t] += qty
            elif op == PLACE_REGION and len(action) == 3 and s.get("version",1) >= 2:
                territory, amount = action[1:]
                if (territory >= 42 or s["owner"][territory] != seat
                        or not 1 <= amount <= s["remaining"]
                        or s["armies"][territory] + amount > MAX_ARMIES):
                    raise ValueError("invalid incremental reinforcement")
                s["armies"][territory] += amount
                s["remaining"] -= amount
                if not s["remaining"]:
                    s["phase"] = "attack"
                return s
            else:
                raise ValueError("reinforce requires a complete allocation")
            s["remaining"] = 0; s["phase"] = "attack"
        elif s["phase"] == "attack":
            if op == 0x30 and len(action) == 1:
                s["phase"] = "fortify"
            elif op in (0x20, ROLL_ONCE) and len(action) == 5:
                if op == ROLL_ONCE and s.get("version",1) < 2:
                    raise ValueError("single-roll battles require World Conquest v2")
                _,source,target,dice,occupy = action
                if source >= 42 or target not in TERRITORIES[source].adjacent:
                    raise ValueError("territories are not adjacent")
                if s["owner"][source] != seat or s["owner"][target] == seat:
                    raise ValueError("not an enemy border")
                if (not 1 <= dice <= 3 or s["armies"][source] < 2 or
                    (s.get("version",1)>=CLASSIC_VERSION and
                     dice>=s["armies"][source])):
                    raise ValueError("invalid attack dice")
                if occupy and occupy > s["armies"][source]-1:
                    raise ValueError("occupation exceeds army supply")
                # One RF action resolves all dice rolls for one border battle.
                # A zero occupation requests "all remaining" on victory.
                while s["armies"][source] > 1 and s["armies"][target] > 0:
                    attacker = sorted((_die(s) for _ in range(min(dice,s["armies"][source]-1))),reverse=True)
                    defender = sorted((_die(s) for _ in range(min(2,s["armies"][target]))),reverse=True)
                    comparisons=[]
                    lost_attack=lost_defense=0
                    for a,d in zip(attacker,defender):
                        if a > d:
                            s["armies"][target] -= 1
                            lost_defense += 1
                        else:
                            s["armies"][source] -= 1
                            lost_attack += 1
                        if _dice_observer is not None:
                            comparisons.append({"left":a,"right":d,
                                                "winner":"attacker" if a>d else "defender"})
                    if _dice_observer is not None:
                        _dice_observer({"groups":[
                            {"label":"Attacker","sides":6,"values":attacker},
                            {"label":"Defender","sides":6,"values":defender}],
                            "comparisons":comparisons,
                            "losses":{"attacker":lost_attack,"defender":lost_defense}})
                    if s["armies"][target] == 0:
                        available = s["armies"][source]-1
                        # The final victorious roll determines the minimum troop
                        # movement, not the original preference or dice cap.
                        if s.get("version",1)>=CLASSIC_VERSION:
                            if occupy and occupy < len(attacker):
                                raise ValueError("must occupy with at least the last attack dice")
                            number=occupy if occupy else available
                        else:
                            number=min(occupy,available) if occupy else available
                        self._capture(s,source,target,number)
                        break
                    if op == ROLL_ONCE:
                        break
            else:
                raise ValueError("invalid attack phase action")
        elif s["phase"] == "fortify":
            if op == 0x41 and len(action) == 1:
                if s.get("version",1)>=CLASSIC_VERSION and s["captured"]:
                    _draw_card(s,seat)
                    s["captured"]=False
                self._next(s)
            elif op == 0x40 and len(action) == 4:
                _,source,target,count=action
                if (source >= 42 or target >= 42 or source == target
                    or not 1 <= count < s["armies"][source]
                    or s["owner"][source] != seat or s["owner"][target] != seat
                    or s["armies"][target]+count > MAX_ARMIES
                    or (s.get("version",1)>=CLASSIC_VERSION and
                        target not in TERRITORIES[source].adjacent)
                    or not _owned_path(s["owner"],seat,source,target)):
                    raise ValueError("invalid connected fortification")
                s["armies"][source] -= count; s["armies"][target] += count
                if s.get("version",1)>=CLASSIC_VERSION and s["captured"]:
                    _draw_card(s,seat)
                    s["captured"]=False
                self._next(s)
            else:
                raise ValueError("invalid fortification")
        else:
            raise ValueError("game already completed")
        return s

    def dice_events(self, before, after, players, actor, action):
        """Reconstruct audited dice for a committed battle, without RF bytes.

        The observer taps the *same combat code* that governs state changes;
        no separate approximation of the RNG or combat formula is maintained.
        A mismatched final state is not shown as an authoritative result.
        """
        if not (isinstance(action,bytes) and len(action)==5 and
                action[0] in (0x20,ROLL_ONCE)):
            return None
        from collections import deque
        from ..dice_events import MAX_ROUNDS
        recorded=deque(maxlen=MAX_ROUNDS)
        total=0
        def observe(round_info):
            nonlocal total
            total+=1
            recorded.append(round_info)
        replayed=self.apply_action(before,players,actor,action,_dice_observer=observe)
        if not total or self.encode_state(replayed)!=self.encode_state(after):
            return None
        source,target=action[1:3]
        # The exact full-battle casualty count comes from before/after troop
        # totals, excluding troop transfers when the territory was captured.
        total_losses=(before["armies"][source]+before["armies"][target]-
                      after["armies"][source]-after["armies"][target])
        captured=before["owner"][target]!=after["owner"][target]
        return {"title":f"{TERRITORIES[source].name} → {TERRITORIES[target].name}",
                "rounds":list(recorded),"total_rounds":total,
                "captured":captured,
                "summary":(f"{'Captured! · ' if captured else ''}{total_losses} total armies lost"
                           f" · {total} dice round{'s' if total!=1 else ''}")}

    def encode_state(self, state):
        n = state["n"]
        version = state.get("version", VERSION)
        if (version not in (LEGACY_VERSION, VERSION, CLASSIC_VERSION) or not 2 <= n <= 6
                or not 0 <= state["turn"] < n or state["phase"] not in PHASES):
            raise ValueError("invalid game metadata")
        head = bytearray((version,n,state["turn"],PHASES.index(state["phase"]),
                          state["remaining"],state["round"]>>8,state["round"]&255))
        head.extend(state["rng"].to_bytes(4,"big"))
        extensions = bytearray()
        if len(state["owner"]) != 42 or len(state["armies"]) != 42:
            raise ValueError("invalid board size")
        for o,a in zip(state["owner"],state["armies"]):
            if o != NEUTRAL and not 0 <= o < n:
                raise ValueError("invalid owner")
            if not 1 <= a <= MAX_ARMIES:
                raise ValueError("invalid army count")
            head.append((o<<5)| (a if a<=30 else 31))
            if a > 30:
                extensions.extend(_varint(a-31))
        if version>=CLASSIC_VERSION:
            if (len(state["hands"])!=n or not 0<=state["trades"]<=255 or
                    not 0<=state["deck_index"]<44 or
                    not 1<=state["card_seed"]<(1<<32) or
                    any(not 0<=mask<(1<<44) for mask in state["hands"])):
                raise ValueError("invalid Risk card state")
            extensions.extend((int(bool(state["captured"])),state["trades"],state["deck_index"]))
            extensions.extend(state["card_seed"].to_bytes(4,"big"))
            for mask in state["hands"]:extensions.extend(mask.to_bytes(6,"big"))
        payload = bytes(head+extensions)
        if len(payload) > 200:
            raise ValueError("World Conquest state too large")
        return payload

    def decode_state(self, payload):
        if len(payload) < 53 or payload[0] not in (LEGACY_VERSION, VERSION, CLASSIC_VERSION):
            raise ValueError("invalid World Conquest state version/length")
        version,n,turn,phase,remaining,hi,lo = payload[:7]
        if not 2 <= n <= 6 or turn >= n or phase > 3:
            raise ValueError("invalid World Conquest metadata")
        rng = int.from_bytes(payload[7:11],"big")
        owner=[]; armies=[]
        extended=[]
        for i,v in enumerate(payload[11:53]):
            o,a = v>>5, v&31
            if o != NEUTRAL and o >= n:
                raise ValueError("invalid territory owner")
            owner.append(o)
            armies.append(a if a !=31 else 0)
            if a == 31: extended.append(i)
        at = 53
        for idx in extended:
            value,at = _read_varint(payload, at)
            armies[idx] = 31+value
        classic={}
        if version>=CLASSIC_VERSION:
            if len(payload)!=at+7+n*6:
                raise ValueError("invalid classic card state length")
            captured,trades,deck_index=payload[at:at+3]
            card_seed=int.from_bytes(payload[at+3:at+7],"big")
            hands=[int.from_bytes(payload[at+7+i*6:at+13+i*6],"big") for i in range(n)]
            if captured>1 or deck_index>=44 or not card_seed or any(hand>>44 for hand in hands):
                raise ValueError("invalid classic card values")
            if any(hands[i]&hands[j] for i in range(n) for j in range(i+1,n)):
                raise ValueError("duplicate Risk card")
            classic=dict(hands=hands,captured=bool(captured),trades=trades,
                         deck_index=deck_index,card_seed=card_seed)
            at=len(payload)
        if at != len(payload) or any(a<1 for a in armies):
            raise ValueError("invalid army inventory")
        finished = phase==3
        winner = turn if finished else -1
        if finished and (any(o != turn for o in owner) if version<CLASSIC_VERSION or n!=2
                         else (1-turn) in owner):
            raise ValueError("invalid winner")
        if not finished and turn not in owner:
            raise ValueError("inactive turn holder")
        if phase != 0 and remaining:
            raise ValueError("unexpected reinforcement reserve")
        if phase == 0 and (not 1 <= remaining <= (255 if version >= CLASSIC_VERSION else _bonus(owner,turn))
                           or (version == LEGACY_VERSION and remaining != _bonus(owner,turn))):
            raise ValueError("incorrect reinforcement budget")
        return {"version":version,"n":n,"owner":owner,"armies":armies,"turn":turn,
                "phase":PHASES[phase],"remaining":remaining,"round":(hi<<8)|lo,
                "rng":rng,"finished":finished,"winner":winner,**classic}

    def describe_action(self, action):
        if not action: raise ValueError("empty action")
        op = action[0]
        if op == 0x10 and len(action)==2 and action[1]<42: return f"reinforce {TERRITORIES[action[1]].name}"
        if op == 0x11 and len(action)>=3 and (len(action)-1)%2==0: return f"allocate reinforcements to {(len(action)-1)//2} regions"
        if op==TRADE_CARDS and len(action)==4:return "trade three Risk cards for armies"
        if op == PLACE_REGION and len(action)==3 and action[1]<42:
            return f"place {action[2]} armies in {TERRITORIES[action[1]].name}"
        if op in (0x20, ROLL_ONCE) and len(action)==5 and action[1]<42 and action[2]<42:
            prefix="roll once" if op==ROLL_ONCE else "fight until resolved"
            return f"{prefix}: {TERRITORIES[action[1]].name} → {TERRITORIES[action[2]].name}"
        if action == b"\x30": return "finish attacks"
        if action == b"\x41": return "finish turn"
        if op == 0x40 and len(action)==4 and action[1]<42 and action[2]<42:
            return f"fortify {TERRITORIES[action[1]].name} → {TERRITORIES[action[2]].name}"
        raise ValueError("invalid action")

    def view_model(self, state, players):
        n = state["n"]; seat = state["turn"]
        owner,armies = state["owner"], state["armies"]
        continent_bonus = [CONTINENTS[i][1] for i in range(6)]
        regions = [{"id": i, "name": t.name, "continent": t.continent, "lon": t.lon,
                    "lat": t.lat, "owner": owner[i], "armies": armies[i],
                    "neighbors": list(t.adjacent),
                    "polygon": region_polygons()[i],
                    "polygons": region_polygon_parts()[i]} for i,t in enumerate(TERRITORIES)]
        scores=[{"name":p,"regions":owner.count(i),"armies":sum(a for o,a in zip(owner,armies) if o==i)}
                for i,p in enumerate(players)]
        return {"kind":"world-conquest","title":self.name,
                "rules":"classic" if state.get("version",1)>=CLASSIC_VERSION else "quick",
                "card_count":[hand.bit_count() for hand in state.get("hands",[])],
                "hand_cards":[card for card in range(44) if state.get("hands",[0]*n)[seat] & (1<<card)]
                    if state.get("version",1)>=CLASSIC_VERSION else [],
                "card_sets":[list(t) for t in valid_card_sets(state["hands"][seat])]
                    if state.get("version",1)>=CLASSIC_VERSION and state["phase"]=="reinforce" else [],
                "trades":state.get("trades",0),
                "step_actions":state.get("version",1)>=2, "phase":state["phase"],
                "round":state["round"],"turn":players[seat], "turn_seat":seat,
                "remaining":state["remaining"],"regions":regions,"scores":scores,
                "continents":[{"name":name,"bonus":bonus} for name,bonus in CONTINENTS],
                "finished":state["finished"],"winner":players[state["winner"]] if state["finished"] else None,
                "lines":[f"Round {state['round']} · {players[seat]} · {state['phase'].title()}",
                         f"Reinforcements to place: {state['remaining']}" if state["phase"]=="reinforce"
                         else "Select a territory to inspect, attack, or fortify."],
                "choices":[{"label":"End attacks","action":[0x30]}] if state["phase"]=="attack" else
                          [{"label":"End turn","action":[0x41]}] if state["phase"]=="fortify" else []}
