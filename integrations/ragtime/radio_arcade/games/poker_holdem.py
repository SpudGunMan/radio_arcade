"""Public-state, heads-up Texas Hold'em and Omaha poker.

The byte-level state intentionally includes all cards. Display concealment is
implemented by clients only. The variants share poker's stable game ID 16.
"""
from copy import deepcopy
from hashlib import sha256
from itertools import combinations
from . import poker_tournament as t

HOLD_EM = "holdem"
OMAHA = "omaha"
MARKERS = {HOLD_EM: 0xA3, OMAHA: 0xA4}
BY_MARKER = {value: key for key, value in MARKERS.items()}
PHASES = ("prebet", "postbet", "between", "showdown")


def best_rank(game, hole, board, variant=HOLD_EM):
    if variant == OMAHA:
        # Omaha requires exactly two hole cards and three community cards.
        combos = (a+b for a in combinations(hole, 2) for b in combinations(board, 3))
    else:
        combos = combinations(hole+board, 5)
    return max(game.rank(list(cards)) for cards in combos)


def deal(s):
    s["hand"] += 1
    if s["hand"] > 65535:
        raise ValueError("match hand counter exhausted")
    seed = s["seed"] + s["hand"].to_bytes(2, "little")
    deck = sorted(range(52), key=lambda c: sha256(seed+bytes([c])).digest())
    count = 2 if s["variant"] == HOLD_EM else 4
    ante = min(t.ANTE, *s["stacks"])
    s.update(hands=[deck[:count], deck[count:count*2]],
             board=deck[count*2:count*2+5],
             deck=deck[count*2+5:], phase="prebet",
             street=0, visible=0, turn=(s["hand"]-1)%2,
             pot=2*ante, committed=[0, 0], checked=0,
             last_winner=-1, last_pot=0, folded=0)
    s["stacks"] = [stack-ante for stack in s["stacks"]]
    if min(s["stacks"]) == 0:
        showdown(s)


def initial(players, seed, limit, variant=HOLD_EM):
    if len(players) != 2 or variant not in MARKERS or limit not in (0, 5, 10):
        raise ValueError("choose a two-player Hold'em or Omaha table")
    s = dict(n=2, variant=variant, limit=limit,
             seed=sha256(str(seed).encode()).digest()[:8],
             hand=0, stacks=[t.STACK, t.STACK],
             finished=False, winner=-1)
    deal(s)
    return s


def showdown(s, winner=None, folded=False):
    if winner is None:
        from .table_games import PokerGame
        ranks = [best_rank(PokerGame, s["hands"][i], s["board"], s["variant"])
                 for i in range(2)]
        winner = 0 if ranks[0] > ranks[1] else 1 if ranks[1] > ranks[0] else -1
    pot = s["pot"]
    if winner < 0:
        s["stacks"][0] += pot // 2
        s["stacks"][1] += pot - pot // 2
    else:
        s["stacks"][winner] += pot
    # A fold ends the hand immediately: never reveal unreached streets.
    # Called all-ins and regular river showdowns show the complete board.
    shown = s["visible"] if folded else 5
    s.update(phase="between", last_winner=winner, last_pot=pot,
             folded=int(folded), pot=0, committed=[0, 0], checked=0,
             turn=0, visible=shown)
    if min(s["stacks"]) == 0 or (s["limit"] and s["hand"] >= s["limit"]):
        s["phase"] = "showdown"
        s["finished"] = True
        a, b = s["stacks"]
        s["winner"] = 0 if a > b else 1 if b > a else -1


def advance(s):
    s["committed"] = [0, 0]
    s["checked"] = 0
    s["street"] += 1
    if min(s["stacks"]) == 0 or s["street"] >= 4:
        showdown(s)
    else:
        s["visible"] = (0, 3, 4, 5)[s["street"]]
        s["phase"] = "postbet"
        s["turn"] = (s["hand"]-1) % 2


def apply(game, old, players, actor, action):
    game.check(old, players, actor)
    if len(action) != 1:
        raise ValueError("invalid poker action")
    s = deepcopy(old)
    code = action[0]
    if s["phase"] == "between":
        if code != t.NEXT:
            raise ValueError("start next hand")
        deal(s)
        return s
    if s["phase"] not in ("prebet", "postbet") or code not in [
            choice["action"][0] for choice in t.choices(s)]:
        raise ValueError("invalid Hold'em/Omaha bet")
    i, j = s["turn"], 1-s["turn"]
    owed = max(s["committed"]) - s["committed"][i]
    if code == t.FOLD:
        showdown(s, j, True)
    elif code == t.CHECK_CALL:
        if owed:
            s["stacks"][i] -= owed
            s["committed"][i] += owed
            s["pot"] += owed
            advance(s)
        elif s["checked"]:
            advance(s)
        else:
            s["checked"] = 1
            s["turn"] = j
    else:
        cap = min(s["stacks"][i]+s["committed"][i],
                  s["stacks"][j]+s["committed"][j])-max(s["committed"])
        increase = min(cap, {t.BET5: 5, t.BET10: 10,
                             t.BET20: 20, t.ALL_IN: cap}[code])
        amount = owed+increase
        s["stacks"][i] -= amount
        s["committed"][i] += amount
        s["pot"] += amount
        s["checked"] = 0
        s["turn"] = j
    return s


def encode(s):
    # 25 public header bytes + all 52 card IDs in a fixed, explicit order.
    return (bytes([MARKERS[s["variant"]], s["limit"], PHASES.index(s["phase"]), s["turn"]])
            + s["hand"].to_bytes(2, "little")
            + s["seed"]
            + bytes([*s["stacks"], s["pot"], *s["committed"],
                     s["checked"], s["street"], s["last_winner"]+1,
                     s["last_pot"], s["folded"], s["visible"],
                     *(card for hand in s["hands"] for card in hand),
                     *s["board"], *s["deck"]]))


def decode(b):
    if (len(b) != 77 or b[0] not in BY_MARKER or b[1] not in (0, 5, 10)
            or b[2] >= len(PHASES) or b[3] > 1
            or sorted(b[25:]) != list(range(52))):
        raise ValueError("invalid Hold'em/Omaha snapshot")
    variant, limit, phase, turn = BY_MARKER[b[0]], b[1], PHASES[b[2]], b[3]
    hand = int.from_bytes(b[4:6], "little")
    a, c, pot, ca, cb, checked, street, last, lastpot, folded, visible = b[14:25]
    count = 2 if variant == HOLD_EM else 4
    if (not hand or (limit and hand > limit) or a+c+pot != 2*t.STACK
            or ca+cb > pot or checked > 1 or street > 4 or last > 2
            or lastpot > 2*t.STACK or folded > 1 or visible > 5
            or (phase == "prebet" and (street != 0 or visible != 0))
            or (phase == "postbet" and (street not in (1,2,3)
                                       or visible != (0,3,4,5)[street]))
            # Accept legacy saves which revealed all five cards on a fold;
            # their view will mask undealt streets. New folded snapshots
            # record the actually reached community-card count.
            or (phase in ("between","showdown") and
                (pot or ca or cb or (not folded and visible != 5) or
                 (folded and visible not in (5,(0,3,4,5,5)[street]))))
            or (phase in ("prebet","postbet") and abs(ca-cb) > (a,c)[turn])
            or (phase == "between" and (min(a,c) == 0 or (limit and hand >= limit)))
            or (phase == "showdown" and min(a,c) > 0 and not (limit and hand == limit))):
        raise ValueError("invalid Hold'em/Omaha counters")
    finished = phase == "showdown"
    winner = (0 if a > c else 1 if c > a else -1) if finished else -1
    cards = b[25:]
    return dict(n=2,variant=variant,limit=limit,seed=b[6:14],hand=hand,
                stacks=[a,c],pot=pot,committed=[ca,cb],checked=checked,
                street=street,last_winner=last-1,last_pot=lastpot,
                folded=folded,visible=visible,phase=phase,turn=turn,
                hands=[list(cards[:count]), list(cards[count:count*2])],
                board=list(cards[count*2:count*2+5]),
                deck=list(cards[count*2+5:]),finished=finished,winner=winner)
