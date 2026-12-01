"""Wayfarer: deterministic shared-world adventure with compact expedition actions.

Engine v3 separates local exploration from shared check-in claims. V1 and v2
snapshots remain readable/playable under their original rules. V3 snapshots
and check-ins have distinct, explicitly versioned binary representations.
"""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from hashlib import sha256
import re

from .table_games import TableGame

VERSION = 3
# V3 shared event tags. Every event is exactly two bytes (type, index).
RELIC_EVENT, SIGIL_EVENT, VAULT_EVENT = 0, 1, 2
CHECKIN_LIMIT = 16
DIRECTIONS = ("north", "east", "south", "west")
PLACES = ("echoing cavern", "forgotten library", "mossy shrine", "ruined hall",
          "crystal grotto", "abandoned guardroom", "sunken vault", "stone gallery")
KEYS = ("amber sigil", "azure sigil", "verdant sigil", "violet sigil")
RIDDLES = ("the sunrise casts its first light", "the sun hangs at its highest",
           "the last light slips beneath the horizon", "the polar star keeps its watch")
# Compass answers to clue variants (east, south, west, north).
RIDDLE_ANSWERS = (1, 2, 3, 0)
# v2 action bytes 0..3 move, 4 search, 5 take sigil, 6..9 answer compass.
ACTION_NAMES = (*DIRECTIONS, "search", "take sigil", *(f"answer {d}" for d in DIRECTIONS))
COMMANDS = {"n": 0, "north": 0, "e": 1, "east": 1,
            "s": 2, "south": 2, "w": 3, "west": 3,
            "search": 4, "take": 5, "get": 5, "collect": 5}


def parse_expedition(text: str, limit: int = 8) -> bytes:
    """Parse text into commands. Legacy RF actions limit to eight commands;
    v3 local-first text frontends allow up to 64 without transmitting them.
    """
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError("invalid expedition limit")
    if not isinstance(text, str):
        raise ValueError("enter a text command")
    tokens = re.split(r"[\s,;]+", text.strip().lower())
    if tokens in (["look"], ["l"], ["inventory"], ["i"], ["inspect"],
                  ["examine"], ["journal"], ["map"], ["read"]):
        return b""
    result = bytearray()
    was_direction = False
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        if token.isdecimal():
            if not was_direction or not 1 <= int(token) <= limit:
                raise ValueError(f"repeat count must follow a direction (1–{limit})")
            result.extend([result[-1]] * (int(token) - 1))
            was_direction = False
        elif token == "answer":
            if index >= len(tokens) or tokens[index] not in COMMANDS or COMMANDS[tokens[index]] >= 4:
                raise ValueError("answer requires north, east, south or west")
            result.append(6 + COMMANDS[tokens[index]])
            index += 1
            was_direction = False
        elif token == "use":
            if index >= len(tokens) or tokens[index] not in ("key", "sigil"):
                raise ValueError("use requires key or sigil; answer the inscription to open it")
            raise ValueError("read the inscription and use 'answer <direction>'")
        elif token in ("key", "sigil") and result and result[-1] == 5:
            continue
        elif token in COMMANDS:
            result.append(COMMANDS[token])
            was_direction = COMMANDS[token] < 4
        else:
            raise ValueError(f"unknown command: {token}")
        if len(result) > limit:
            raise ValueError(f"maximum {limit} steps per expedition")
    if not result:
        raise ValueError("enter a direction, search, take, or answer")
    return bytes(result)


def _digest(seed: int, tag: bytes, index: int) -> bytes:
    return sha256(tag + seed.to_bytes(8, "big") + bytes([index])).digest()


def room(seed: int, index: int):
    """V1 room generator retained for old snapshots and familiar topography."""
    if not 0 <= index < 256:
        raise ValueError("invalid room")
    h = _digest(seed, b"wayfarer-v1", index)
    return PLACES[h[0] % len(PLACES)], bool(h[1] < 64 and index != 0)


def relic_slots(seed):
    return tuple(i for i in range(256) if room(seed, i)[1])


@lru_cache(maxsize=128)
def story_positions(seed: int):
    """The four unique sigils and four puzzle vaults are seed-defined assets."""
    ordered = sorted(range(1, 256), key=lambda pos: _digest(seed, b"wayfarer-story-v2", pos))
    return tuple(ordered[:4]), tuple(ordered[4:8])


def world_room(seed: int, index: int):
    title, relic = room(seed, index)
    return title, relic or index in story_positions(seed)[1]


@lru_cache(maxsize=128)
def world_relic_slots(seed: int):
    return tuple(i for i in range(256) if world_room(seed, i)[1])


def story_object(seed, index):
    keys, vaults = story_positions(seed)
    if index in keys:
        return ("sigil", keys.index(index))
    if index in vaults:
        return ("vault", vaults.index(index))
    return None


def puzzle_answer(seed, vault):
    return RIDDLE_ANSWERS[_digest(seed, b"wayfarer-riddle-v2", vault)[0] & 3]


def room_prose(seed, index, inventory=0, gates=0, keys_claimed=0, claimed=0):
    title, relic = world_room(seed, index)
    h = _digest(seed, b"wayfarer-prose-v2", index)
    textures = ("Dust drifts through slanting shafts of light.",
                "An old lantern swings without a breeze.",
                "Faint scratches mark the worn stone.",
                "Water whispers somewhere beyond the walls.",
                "A faded inscription describes travellers who came before you.",
                "Your footsteps stir echoes from an empty passage.")
    parts = [f"The {title}. {textures[h[0] % len(textures)]}"]
    obj = story_object(seed, index)
    if obj:
        kind, slot = obj
        if kind == "sigil":
            parts.append(f"A {KEYS[slot]} rests here." if not keys_claimed >> slot & 1
                         else f"The pedestal once held the {KEYS[slot]}.")
        else:
            variant = _digest(seed, b"wayfarer-riddle-v2", slot)[0] & 3
            parts.append(f"A sealed vault bears the mark of the {KEYS[slot]}. "
                         + ("The mechanism stands open." if gates >> slot & 1 else
                            f"Its inscription says: remember where {RIDDLES[variant]}.") )
            if not gates >> slot & 1:
                parts.append("You carry its matching sigil." if inventory >> slot & 1
                             else "Its matching sigil is not in your inventory.")
    if relic and not claimed >> index & 1:
        if obj and obj[0] == "vault" and not gates >> obj[1] & 1:
            parts.append("A relic shines behind the locked vault door.")
        else:
            parts.append("A relic glimmers among the stones. Search to collect it.")
    return " ".join(parts)


def step(index, direction):
    y, x = divmod(index, 16)
    dy, dx = ((-1, 0), (0, 1), (1, 0), (0, -1))[direction]
    y, x = y + dy, x + dx
    if not (0 <= x < 16 and 0 <= y < 16):
        raise ValueError("the passage ends")
    return y * 16 + x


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
        if type(seed) is not int or not 0 <= seed < 1 << 64:
            raise ValueError("world seed must be a 64-bit unsigned session ID")
        return dict(version=VERSION, n=len(players), seed=seed, turn=0,
                    positions=[0] * len(players), scores=[0] * len(players),
                    claimed=0, inventory=[0] * len(players), gates=0,
                    finished=False, winner=-1)

    def can_act(self, state, players, actor):
        self.validate_roster(state, players)
        return not state["finished"] and actor in players if state.get("version") == 3 else actor == self.current_player(state, players)

    def _checkin(self, state, players, actor, action):
        """Commutative input intentions, first confirmed claim wins.

        A check-in never uses local coordinates or rewinds exploration. The
        coordinator serializes concurrent check-ins; duplicates become no-ops.
        Gate opening requires the actor's *confirmed* matching sigil (possibly
        claimed earlier in this same batch), so losing a contested sigil cannot
        permit a phantom gate opening.
        """
        self.validate_roster(state, players)
        if actor not in players or state["finished"]:
            raise ValueError("not a participating active station")
        if (not isinstance(action, bytes) or not 3 <= len(action) <= 1+2*CHECKIN_LIMIT
                or len(action)%2 != 1 or action[0] != 0xFE):
            raise ValueError("check-in requires a versioned event batch")
        s = deepcopy(state)
        seat = players.index(actor)
        keys, vaults = story_positions(s["seed"])
        for kind, index in zip(action[1::2], action[2::2]):
            if kind == RELIC_EVENT:
                if not world_room(s["seed"], index)[1]:
                    raise ValueError("not a generated relic")
                if index in vaults and not s["gates"] >> vaults.index(index) & 1:
                    continue  # A still-sealed vault cannot be looted.
                if s["claimed"] >> index & 1 or s["scores"][seat] >= 8:
                    continue  # Already claimed, or this player's relic goal is met.
                s["claimed"] |= 1 << index
                s["scores"][seat] += 1
            elif kind == SIGIL_EVENT:
                if index >= 4:
                    raise ValueError("invalid sigil index")
                if any(mask >> index & 1 for mask in s["inventory"]):
                    continue
                s["inventory"][seat] |= 1 << index
            elif kind == VAULT_EVENT:
                if index >= 4:
                    raise ValueError("invalid vault index")
                if s["inventory"][seat] >> index & 1:
                    s["gates"] |= 1 << index
                # An unowned sigil is a speculative local event, not authority.
            else:
                raise ValueError("unknown world event")
            if s["scores"][seat] >= 8 and s["gates"]:
                s["finished"], s["winner"] = True, seat
                break
        return s

    def _expedition(self, state, players, actor, action):
        self.check(state, players, actor)
        version = state.get("version", 1)
        high = 4 if version == 1 else 9
        if not isinstance(action, bytes) or not 1 <= len(action) <= 8 or any(a > high for a in action):
            raise ValueError("expedition must contain 1–8 valid movement or interaction commands")
        s = deepcopy(state)
        seat = s["turn"]
        visited = [s["positions"][seat]]
        events = []
        for a in action:
            pos = s["positions"][seat]
            if a < 4:
                pos = step(pos, a)
                s["positions"][seat] = pos
                visited.append(pos)
            elif a == 4:
                name, has_relic = (room if version == 1 else world_room)(s["seed"], pos)
                obj = story_object(s["seed"], pos) if version == 2 else None
                if obj and obj[0] == "vault" and not s["gates"] >> obj[1] & 1:
                    events.append("A sealed vault protects the relic.")
                elif has_relic and not s["claimed"] >> pos & 1:
                    s["claimed"] |= 1 << pos
                    s["scores"][seat] += 1
                    events.append(f"You recovered a relic from the {name}.")
                else:
                    events.append("You find nothing new.")
            elif a == 5:
                obj = story_object(s["seed"], pos)
                if obj and obj[0] == "sigil":
                    slot = obj[1]
                    if not any(mask >> slot & 1 for mask in s["inventory"]):
                        s["inventory"][seat] |= 1 << slot
                        events.append(f"You take the {KEYS[slot]}.")
                    else:
                        events.append("The pedestal is empty.")
                else:
                    events.append("There is no sigil to take here.")
            else:
                obj = story_object(s["seed"], pos)
                if not obj or obj[0] != "vault":
                    raise ValueError("there is no inscribed vault here")
                slot = obj[1]
                if not s["inventory"][seat] >> slot & 1:
                    raise ValueError(f"you need the {KEYS[slot]} to solve this vault")
                if a - 6 != puzzle_answer(s["seed"], slot):
                    raise ValueError("that direction does not answer the inscription")
                if not s["gates"] >> slot & 1:
                    s["gates"] |= 1 << slot
                    events.append(f"The {KEYS[slot]} resonates; the vault opens.")
                else:
                    events.append("The vault is already open.")
            if s["scores"][seat] >= 8 and (version == 1 or s["gates"]):
                s["finished"], s["winner"] = True, seat
                break
        if not s["finished"]:
            s["turn"] = (seat + 1) % s["n"]
        return s, visited, events

    def apply_action(self, state, players, actor, action):
        return (self._checkin(state, players, actor, action) if state.get("version") == 3
                else self._expedition(state, players, actor, action)[0])

    def preview_expedition(self, state, players, actor, commands):
        """Local simulation only. This method never commits or transmits."""
        if state.get("version") == 3:
            raise ValueError("v3 previews require a station-local position and event queue")
        action = parse_expedition(commands) if isinstance(commands, str) else commands
        if action:
            projected, visited, events = self._expedition(state, players, actor, action)
        else:
            projected, visited, events = state, [state["positions"][players.index(actor)]], []
        seat = players.index(actor)
        pos = projected["positions"][seat]
        title, relic = (room if projected.get("version", 1) == 1 else world_room)(projected["seed"], pos)
        obj = story_object(projected["seed"], pos) if projected.get("version", 1) == 2 else None
        held = projected.get("inventory", [0] * projected["n"])[seat]
        keys_claimed = 0
        for mask in projected.get("inventory", []): keys_claimed |= mask
        return dict(location=pos, room=title,
                    description=room_prose(projected["seed"], pos, held, projected.get("gates", 0), keys_claimed, projected["claimed"])
                    if projected.get("version", 1) == 2 else title,
                    relic_available=relic and not projected["claimed"] >> pos & 1,
                    score=projected["scores"][seat],
                    collected=projected["scores"][seat] - state["scores"][seat],
                    inventory=[KEYS[i] for i in range(4) if held >> i & 1],
                    object=obj[0] if obj else None, events=events, visited=visited,
                    finished=projected["finished"])

    def encode_state(self, s):
        version = s.get("version", 1)
        slots = relic_slots(s["seed"]) if version == 1 else world_relic_slots(s["seed"])
        packed = sum(1 << j for j, room_id in enumerate(slots) if s["claimed"] >> room_id & 1)
        header = (bytes([version, s["n"], s["turn"]]) + s["seed"].to_bytes(8, "big")
                  + bytes(s["positions"]) + bytes(s["scores"]))
        if version == 3:
            # Local player locations are NOT shared. Third header byte remains
            # a reserved zero for versions and robust v1/v2 separation.
            header = bytes([3, s["n"], 0]) + s["seed"].to_bytes(8, "big") + bytes(s["scores"])
            header += bytes(s["inventory"]) + bytes((s["gates"],))
        elif version == 2:
            header += bytes(s["inventory"]) + bytes((s["gates"],))
        elif version != 1:
            raise ValueError("unknown Wayfarer state version")
        return header + packed.to_bytes((len(slots) + 7) // 8, "big")

    def decode_state(self, b):
        if len(b) < 11 or b[0] not in (1, 2, 3) or not 1 <= b[1] <= 4 or b[2] >= b[1]:
            raise ValueError("invalid Wayfarer snapshot")
        version, n, turn = b[:3]
        seed = int.from_bytes(b[3:11], "big")
        slots = relic_slots(seed) if version == 1 else world_relic_slots(seed)
        size = (len(slots) + 7) // 8
        expected = (12+2*n+size if version == 3 else 11+2*n+(n+1 if version == 2 else 0)+size)
        if len(b) != expected:
            raise ValueError("invalid Wayfarer snapshot length")
        if version == 3:
            if turn != 0:
                raise ValueError("reserved check-in turn byte must be zero")
            positions = [0]*n  # local-only; NOT present in the snapshot
            scores = list(b[11:11+n])
            offset = 11+n
        else:
            positions = list(b[11:11+n])
            scores = list(b[11+n:11+2*n])
            offset = 11+2*n
        inventory = list(b[offset:offset+n]) if version >= 2 else [0]*n
        gates = b[offset+n] if version >= 2 else 0
        packed = int.from_bytes(b[-size:], "big")
        if packed >> len(slots):
            raise ValueError("nonzero claim padding")
        claimed = sum(1 << room_id for j, room_id in enumerate(slots) if packed >> j & 1)
        if (sum(scores) != claimed.bit_count() or max(scores) > 8
            or scores.count(8) > 1 or (version != 3 and 8 in scores and scores[turn] != 8)
            or any(mask & ~15 for mask in inventory)
            or sum(mask.bit_count() for mask in inventory) != (inventory[0] | (inventory[1] if n > 1 else 0)
                                                             | (inventory[2] if n > 2 else 0)
                                                             | (inventory[3] if n > 3 else 0)).bit_count()
            or gates & ~15
            or any(gates >> slot & 1 and not any(mask >> slot & 1 for mask in inventory) for slot in range(4))
            or (version >= 2 and any(claimed >> vault & 1 and not gates >> slot & 1
                                     for slot, vault in enumerate(story_positions(seed)[1])))
            or (version >= 2 and 8 in scores and not gates)):
            raise ValueError("inconsistent Wayfarer snapshot")
        result = dict(version=version, n=n, seed=seed, turn=turn,
                      positions=positions, scores=scores, claimed=claimed,
                      finished=8 in scores, winner=scores.index(8) if 8 in scores else -1)
        if version >= 2:
            result.update(inventory=inventory, gates=gates)
        return result

    def describe_action(self, action):
        if (isinstance(action, bytes) and len(action)%2 == 1 and 3 <= len(action) <= 1+2*CHECKIN_LIMIT
                and action[0] == 0xFE and all(a in (0,1,2) for a in action[1::2])):
            names = ("relic", "sigil", "vault")
            return "check in: " + ", ".join(f"{names[kind]} #{index}" for kind,index in zip(action[1::2],action[2::2]))
        if not isinstance(action, bytes) or not 1 <= len(action) <= 8 or any(a > 9 for a in action):
            raise ValueError("invalid expedition")
        return ", ".join(ACTION_NAMES[a] for a in action)

    def view_model(self, s, players):
        seat = s["turn"]
        pos = s["positions"][seat]
        version = s.get("version", 1)
        title, relic = (room if version == 1 else world_room)(s["seed"], pos)
        obj = story_object(s["seed"], pos) if version >= 2 else None
        held = s.get("inventory", [0]*s["n"])[seat]
        masks = s.get("inventory", [])
        keys_claimed = 0
        for mask in masks: keys_claimed |= mask
        description = (room_prose(s["seed"], pos, held, s.get("gates", 0), keys_claimed, s["claimed"])
                       if version >= 2 else ("An unclaimed relic glimmers here." if relic and not s["claimed"] >> pos & 1 else "No unclaimed relic here."))
        lines = [f"{players[seat]} — {title.title()} ({pos%16+1}, {pos//16+1})", description,
                 "Relics: " + " · ".join(f"{p}: {s['scores'][i]}/8" for i, p in enumerate(players))]
        if version >= 2:
            lines.append("Inventory: " + (", ".join(KEYS[i] for i in range(4) if held >> i & 1) or "empty"))
            lines.append(f"Opened vaults: {s['gates'].bit_count()}/4 · To win: eight relics and one opened vault")
        choices = []
        if not s["finished"] and version != 3:
            choices.append(dict(label="Search / pass", action=[4]))
            if obj and obj[0] == "sigil" and not keys_claimed >> obj[1] & 1:
                choices.append(dict(label=f"Take {KEYS[obj[1]]}", action=[5]))
            if obj and obj[0] == "vault" and held >> obj[1] & 1 and not s["gates"] >> obj[1] & 1:
                choices.extend(dict(label=f"Answer {direction}", action=[6+d]) for d, direction in enumerate(DIRECTIONS))
            for d, direction in enumerate(DIRECTIONS):
                dest = pos
                for length in range(1, 5):
                    try: dest = step(dest, d)
                    except ValueError: break
                    if length == 1 or length == 4 or ((room if version == 1 else world_room)(s["seed"], dest)[1] and not s["claimed"] >> dest & 1):
                        choices.append(dict(label=f"{direction.title()} ×{length} + search", action=[d]*length+[4]))
        tiles = []
        for room_id in range(256):
            room_title, has_relic = (room if version == 1 else world_room)(s["seed"], room_id)
            code = PLACES.index(room_title) | (8 if has_relic else 0)
            if version >= 2:
                obj_at = story_object(s["seed"], room_id)
                if obj_at: code |= 16 if obj_at[0] == "sigil" else 32
            tiles.append(code)
        keys, vaults = story_positions(s["seed"]) if version >= 2 else ((), ())
        return self.view(s, players, self.name, lines, choices, scores=dict(zip(players, s["scores"])),
                         location=pos, seed=f"{s['seed']:016X}", tile_codes=tiles,
                         claimed_rooms=[i for i in range(256) if s["claimed"] >> i & 1],
                         version=version, description=description,
                         inventory=[KEYS[i] for i in range(4) if held >> i & 1],
                         keys_claimed=keys_claimed, gates=s.get("gates", 0),
                         object=obj[0] if obj else None, anytime=(version==3),
                         world_objects={"keys": list(keys), "vaults": list(vaults),
                                        "answers": [puzzle_answer(s["seed"], i) for i in range(4)]},
                         inventory_mask=held)
