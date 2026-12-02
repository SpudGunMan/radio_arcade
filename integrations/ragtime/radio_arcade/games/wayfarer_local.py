"""V3 Wayfarer local-first world exploration (pure functions, no I/O or RF).

Positions, inspected prose, and *intentions* live on a particular station.
The coordinator only adjudicates unique shared-world events on check-in.
"""
from __future__ import annotations
from .wayfarer import (KEYS, RELIC_EVENT, SIGIL_EVENT, VAULT_EVENT, CHECKIN_LIMIT,
                       room, world_room, step, story_object, puzzle_answer,
                       room_prose, parse_expedition)


def _effective(state, player, events):
    seat = player
    claimed = state["claimed"]
    keys_claimed = 0
    for mask in state["inventory"]:
        keys_claimed |= mask
    held = state["inventory"][seat]
    gates = state["gates"]
    for kind, index in events:
        if kind == RELIC_EVENT: claimed |= 1 << index
        elif kind == SIGIL_EVENT:
            keys_claimed |= 1 << index
            held |= 1 << index
        elif kind == VAULT_EVENT: gates |= 1 << index
    return claimed, keys_claimed, held, gates


def describe_local(state, seat, position, events):
    claimed, keys_claimed, held, gates = _effective(state, seat, events)
    title, relic = world_room(state["seed"], position)
    return dict(location=position, room=title,
                description=room_prose(state["seed"], position, held, gates, keys_claimed, claimed),
                inventory=[KEYS[i] for i in range(4) if held >> i & 1],
                inventory_mask=held, keys_claimed=keys_claimed, gates=gates,
                relic_available=relic and not claimed >> position & 1,
                provisional_score=min(8,state["scores"][seat] + sum(kind == RELIC_EVENT for kind, _ in events)),
                pending_events=[list(item) for item in events],
                object=(story_object(state["seed"], position) or (None,))[0])


def simulate(state, seat: int, position: int, staged, commands: str | bytes):
    """Simulate a local walk with provisional claims; never mutate inputs."""
    if state.get("version") != 3:
        raise ValueError("local-first exploration requires a v3 world")
    action = parse_expedition(commands,limit=64) if isinstance(commands, str) else commands
    if not isinstance(action, bytes) or len(action) > 64 or any(code > 9 for code in action):
        raise ValueError("invalid local expedition")
    events = [tuple(event) for event in staged]
    visited = [position]
    narrative = []
    for code in action:
        if code < 4:
            position = step(position, code)
            visited.append(position)
            continue
        claimed, keys_claimed, held, gates = _effective(state, seat, events)
        obj = story_object(state["seed"], position)
        if code == 4:
            if obj and obj[0] == "vault" and not gates >> obj[1] & 1:
                narrative.append("The vault remains sealed.")
            elif world_room(state["seed"], position)[1] and not claimed >> position & 1:
                events.append((RELIC_EVENT, position))
                narrative.append("A relic is marked for check-in; another station may claim it first.")
            else:
                narrative.append("Nothing new to claim here.")
        elif code == 5:
            if obj and obj[0] == "sigil" and not keys_claimed >> obj[1] & 1:
                events.append((SIGIL_EVENT, obj[1]))
                narrative.append(f"The {KEYS[obj[1]]} is provisionally in your pack.")
            else:
                narrative.append("No unclaimed sigil here.")
        else:
            if not obj or obj[0] != "vault":
                raise ValueError("there is no inscribed vault here")
            slot = obj[1]
            if not held >> slot & 1:
                raise ValueError(f"you need the {KEYS[slot]} to solve this vault")
            if code - 6 != puzzle_answer(state["seed"], slot):
                raise ValueError("that direction does not answer the inscription")
            if not gates >> slot & 1:
                events.append((VAULT_EVENT, slot))
                narrative.append("The vault opens provisionally; confirm at check-in.")
            else:
                narrative.append("The mechanism is already open.")
    result = describe_local(state, seat, position, events)
    result.update(visited=visited, events=narrative, new_events=len(events)-len(staged),
                  pending_count=len(events))
    return result


def compact_events(state, seat, staged):
    """Drop already-confirmed/contested events before transmitting.

    Returns (useful events, skipped) while preserving event order. A gate
    requires a matching sigil either already confirmed for this actor, or
    queued as an earlier usable event in this same check-in.
    """
    events = []
    skipped = []
    claimed = state["claimed"]
    key_owners = [next((i for i, mask in enumerate(state["inventory"]) if mask >> slot & 1), None)
                  for slot in range(4)]
    gates = state["gates"]
    score = state["scores"][seat]
    for raw in staged:
        kind, index = raw
        if kind == RELIC_EVENT:
            if claimed >> index & 1:
                skipped.append([kind, index, "already claimed"]);continue
            if score >= 8:
                skipped.append([kind, index, "relic goal already met"]);continue
            if story_object(state["seed"], index) and story_object(state["seed"], index)[0] == "vault":
                slot = story_object(state["seed"], index)[1]
                if not gates >> slot & 1:
                    # It may have been opened earlier in the same pending batch.
                    if not (VAULT_EVENT, slot) in events:
                        skipped.append([kind,index,"vault still sealed"]);continue
            claimed |= 1 << index
            score += 1
        elif kind == SIGIL_EVENT:
            if key_owners[index] is not None:
                skipped.append([kind,index,"sigil already owned"]);continue
            key_owners[index] = seat
        elif kind == VAULT_EVENT:
            if gates >> index & 1:
                skipped.append([kind,index,"vault already open"]);continue
            if key_owners[index] != seat:
                skipped.append([kind,index,"matching sigil not confirmed"]);continue
            gates |= 1 << index
        else:
            raise ValueError("invalid pending world event")
        events.append((kind,index))
    return events, skipped


# Queue small discoveries locally on slow modes. A third useful shared
# change flushes the batch on that specific player action. Players can also
# deliberately camp to share a smaller batch; neither path runs on a timer.
AUTO_BATCH_TARGET = 3


def transmit_intent(state, seat, staged, actions: bytes, *, can_send: bool,
                    camp: bool = False) -> bool:
    """Pure prediction: exactly which explicit action may submit RF.

    Walking and looking never transmit, regardless of the pending count.
    Pending but contested/duplicate events cannot trigger an empty packet.
    """
    if not can_send:
        return False
    useful, _ = compact_events(state, seat, staged)
    if camp:
        return bool(useful)
    return any(code >= 4 for code in actions) and len(useful) >= AUTO_BATCH_TARGET


def pack_checkin(events):
    if not 1 <= len(events) <= CHECKIN_LIMIT:
        raise ValueError(f"check-in requires 1–{CHECKIN_LIMIT} world events")
    return b"\xfe" + bytes(byte for kind, index in events for byte in (kind,index))
