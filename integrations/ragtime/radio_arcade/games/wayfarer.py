"""Wayfarer v1: public seeded dungeon, atomic multi-step expeditions."""
from hashlib import sha256
from copy import deepcopy
import re
from .table_games import TableGame

VERSION = 1
DIRECTIONS = ("north", "east", "south", "west")
PLACES = ("echoing cavern", "forgotten library", "mossy shrine", "ruined hall",
          "crystal grotto", "abandoned guardroom", "sunken vault", "stone gallery")

COMMANDS = {"n": 0, "north": 0, "e": 1, "east": 1,
            "s": 2, "south": 2, "w": 3, "west": 3,
            "search": 4, "take": 4, "get": 4}


def parse_expedition(text: str) -> bytes:
    """Compose up to eight actions locally; this function never sends radio traffic.

    Accepts 'north 3, east, search' and compass abbreviations. 'look' is a
    strictly local no-op; clients must not send an empty expedition.
    """
    if not isinstance(text, str):
        raise ValueError("enter a text command")
    tokens = re.split(r"[\s,;]+", text.strip().lower())
    if tokens == ["look"] or tokens == ["l"]:
        return b""
    result = bytearray()
    previous_was_direction = False
    for token in tokens:
        if not token:
            continue
        if token.isdecimal():
            if not previous_was_direction or not 1 <= int(token) <= 8:
                raise ValueError("repeat count must follow a direction (1–8)")
            # The previous command has already been included once.
            result.extend([result[-1]] * (int(token) - 1))
            previous_was_direction = False
        elif token in COMMANDS:
            result.append(COMMANDS[token])
            previous_was_direction = COMMANDS[token] != 4
        else:
            raise ValueError(f"unknown command: {token}")
        if len(result) > 8:
            raise ValueError("maximum eight steps per expedition")
    if not result:
        raise ValueError("enter a direction, search, or look")
    return bytes(result)


def room(seed, index):
    if not 0 <= index < 256:
        raise ValueError("invalid room")
    h = sha256(b"wayfarer-v1" + seed.to_bytes(8, "big") + bytes([index])).digest()
    return PLACES[h[0] % len(PLACES)], bool(h[1] < 64 and index != 0)

def relic_slots(seed):
    """Stable seed-derived positions; only these need a claim bit on air."""
    return tuple(i for i in range(256) if room(seed, i)[1])


def step(index, direction):
    y, x = divmod(index, 16)
    dy, dx = ((-1,0),(0,1),(1,0),(0,-1))[direction]
    y, x = y+dy, x+dx
    if not (0 <= x < 16 and 0 <= y < 16):
        raise ValueError("the passage ends")
    return y*16+x

class WayfarerGame(TableGame):
    game_id = 18
    key = "wayfarer"
    name = "Wayfarer"
    min_players = 1
    max_players = 4
    ui_clients = ("desktop", "tui", "web", "ragtime")

    def new_state(self, players):
        return self.new_seeded_state(players, 0)

    def new_seeded_state(self, players, seed):
        self.roster(players)
        if not isinstance(seed, int) or not 0 <= seed < 1 << 64:
            raise ValueError("world seed must be a 64-bit unsigned session ID")
        return dict(n=len(players), seed=seed, turn=0, positions=[0]*len(players),
                    scores=[0]*len(players), claimed=0, finished=False, winner=-1)

    def apply_action(self, state, players, actor, action):
        self.check(state, players, actor)
        if not isinstance(action, bytes) or not 1 <= len(action) <= 8 or any(a > 4 for a in action):
            raise ValueError("expedition must contain 1–8 movement/search commands")
        s = deepcopy(state)
        seat = s["turn"]
        for a in action:
            pos = s["positions"][seat]
            if a < 4:
                s["positions"][seat] = step(pos, a)
            elif room(s["seed"], pos)[1] and not (s["claimed"] >> pos) & 1:
                s["claimed"] |= 1 << pos
                s["scores"][seat] += 1
                if s["scores"][seat] == 8:
                    s["finished"], s["winner"] = True, seat
                    break
        if not s["finished"]:
            s["turn"] = (seat+1) % s["n"]
        return s

    def preview_expedition(self, state, players, actor, commands):
        """Authoritative local simulation, without modifying the shared state."""
        action = parse_expedition(commands) if isinstance(commands, str) else commands
        projected = self.apply_action(state, players, actor, action) if action else state
        seat = players.index(actor)
        pos = projected["positions"][seat]
        name, relic = room(projected["seed"], pos)
        return dict(location=pos, room=name, relic_available=relic and not (projected["claimed"] >> pos & 1),
                    score=projected["scores"][seat], collected=projected["scores"][seat] - state["scores"][seat],
                    finished=projected["finished"])

    def encode_state(self, s):
        slots = relic_slots(s["seed"])
        claims = sum(1 << j for j, index in enumerate(slots) if s["claimed"] >> index & 1)
        claim_size = (len(slots) + 7) // 8
        return (bytes([VERSION, s["n"], s["turn"]]) + s["seed"].to_bytes(8, "big")
                + bytes(s["positions"]) + bytes(s["scores"])
                + claims.to_bytes(claim_size, "big"))

    def decode_state(self, b):
        if len(b) < 11 or b[0] != VERSION or not 1 <= b[1] <= 4 or b[2] >= b[1]:
            raise ValueError("invalid Wayfarer snapshot")
        n, turn = b[1:3]
        seed = int.from_bytes(b[3:11], "big")
        slots = relic_slots(seed)
        claim_size = (len(slots) + 7) // 8
        if len(b) != 11 + 2*n + claim_size:
            raise ValueError("invalid Wayfarer snapshot length")
        positions = list(b[11:11+n])
        scores = list(b[11+n:11+2*n])
        packed = int.from_bytes(b[11+2*n:], "big")
        if packed >> len(slots):
            raise ValueError("nonzero claim padding")
        claimed = sum(1 << index for j, index in enumerate(slots) if packed >> j & 1)
        if (sum(scores) != claimed.bit_count() or max(scores) > 8 or scores.count(8) > 1
            or any(not room(seed,i)[1] for i in range(256) if claimed >> i & 1)
            or (8 in scores and scores[turn] != 8)):
            raise ValueError("inconsistent Wayfarer snapshot")
        return dict(n=n, seed=seed, turn=turn, positions=positions, scores=scores,
                    claimed=claimed, finished=8 in scores, winner=scores.index(8) if 8 in scores else -1)

    def describe_action(self, action):
        if not 1 <= len(action) <= 8 or any(a > 4 for a in action):
            raise ValueError("invalid expedition")
        return ", ".join((*DIRECTIONS,"search")[a] for a in action)

    def view_model(self, s, players):
        seat = s["turn"]
        pos = s["positions"][seat]
        name, relic = room(s["seed"], pos)
        lines = [f"{players[seat]} — {name.title()} ({pos%16+1}, {pos//16+1})",
                 "An unclaimed relic glimmers here." if relic and not (s["claimed"] >> pos)&1 else "No unclaimed relic here.",
                 "Relics: " + " · ".join(f"{p}: {s['scores'][i]}/8" for i,p in enumerate(players))]
        choices = []
        if not s["finished"]:
            choices.append(dict(label="Search / pass", action=[4]))
            for d, name in enumerate(DIRECTIONS):
                dest = pos
                for length in range(1,5):
                    try: dest = step(dest, d)
                    except ValueError: break
                    if length == 1 or length == 4 or (room(s["seed"], dest)[1] and not (s["claimed"] >> dest)&1):
                        choices.append(dict(label=f"{name.title()} ×{length} + search",action=[d]*length+[4]))
        # Local HTTP/native UI metadata: derived exclusively from the shared
        # seed. This list is NEVER stored in or sent with the radio snapshot.
        tile_codes = []
        for i in range(256):
            title, has_relic = room(s["seed"], i)
            tile_codes.append(PLACES.index(title) | (8 if has_relic else 0))
        return self.view(s, players, self.name, lines, choices, scores=dict(zip(players,s["scores"])),
                         location=pos, seed=f"{s['seed']:016X}", tile_codes=tile_codes,
                         claimed_rooms=[i for i in range(256) if s["claimed"] >> i & 1])
