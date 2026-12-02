"""Shared dice result UI contract for Radio Arcade games (no RF metadata).

Games may opt in by exposing a public ``dice_events(before, after, players,
actor, action)`` method returning a mapping with ``title``, ``rounds`` and
``summary``. Each round has labeled groups of numbered dice and independent
results. The engine reconstructs those records from *committed*, adjacent
public state snapshots and a known action. Never broadcast rolls separately;
never infer an outcome across a snapshot gap.

Canonical UI schema:
  {revision, actor, game, title, summary, total_rounds, rounds: [
     {groups: [{label, sides, values: [int, ...]}, ...],
      comparisons: [{left, right, winner}, ...],
      losses: {attacker: int, defender: int}}
  ], captured?: bool}

Roll groups are intentionally generic: future games can use 2d6, 3d8, d20,
or opposing dice pools without adding a new browser or native widget.
"""
from __future__ import annotations
from functools import lru_cache

MAX_EVENTS = 4
MAX_ROUNDS = 10
MAX_DICE = 12


def _normalise(event: dict, revision: int, actor: str, game_key: str) -> dict:
    """Bound and validate a game's optional public dice presentation data."""
    if not isinstance(event, dict):
        raise ValueError("dice record must be a dictionary")
    total = event.get("total_rounds", 0)
    if type(total) is not int or total < 1:
        raise ValueError("dice event needs a real roll")
    raw = event.get("rounds")
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ROUNDS or len(raw) > total:
        raise ValueError("invalid recent dice rounds")
    rounds = []
    for entry in raw:
        groups = entry.get("groups")
        if not isinstance(groups, list) or not 1 <= len(groups) <= 4:
            raise ValueError("invalid dice groups")
        cleaned = []
        for group in groups:
            sides = group.get("sides")
            values = group.get("values")
            name = str(group.get("label", ""))[:24]
            if type(sides) is not int or not 2 <= sides <= 100 or not name or not isinstance(values, list) or not 1 <= len(values) <= MAX_DICE:
                raise ValueError("invalid dice group")
            if any(type(v) is not int or not 1 <= v <= sides for v in values):
                raise ValueError("die outside its range")
            cleaned.append(dict(label=name, sides=sides, values=list(values)))
        comparisons=[]
        for cmp in entry.get("comparisons", []):
            if (type(cmp.get("left")) is not int or type(cmp.get("right")) is not int
                    or cmp.get("winner") not in ("attacker", "defender", "tie")):
                raise ValueError("invalid dice comparison")
            comparisons.append({"left":cmp["left"],"right":cmp["right"],"winner":cmp["winner"]})
        if len(comparisons)>MAX_DICE:
            raise ValueError("too many comparisons")
        losses=entry.get("losses",{})
        if not isinstance(losses,dict) or any(type(losses.get(side,0)) is not int or
                                               not 0 <= losses.get(side,0) <= MAX_DICE
                                               for side in ("attacker", "defender")):
            raise ValueError("invalid round losses")
        rounds.append({"groups":cleaned,"comparisons":comparisons,
                       "losses":{side:losses.get(side,0) for side in ("attacker","defender")}})
    summary=str(event.get("summary",""))[:160]
    return {"revision":revision,"actor":actor,"game":game_key,
            "title":str(event.get("title","Dice roll"))[:90],
            "summary":summary,"total_rounds":total,"rounds":rounds,
            "captured":bool(event.get("captured",False))}


@lru_cache(maxsize=256)
def _cached_game_dice(game, prior_bytes, next_bytes, players, actor, body):
    """Memoize deterministic replays across repeated session refreshes."""
    return game.dice_events(game.decode_state(prior_bytes),game.decode_state(next_bytes),
                            players,actor,body)


def recent_dice_events(game, players, moves, snapshots, *, limit: int = MAX_EVENTS):
    """Replay public committed actions only when both snapshots exist.

    The protocol method is optional; games without dice need no changes.
    Late-joining stations see only the rolls whose pre-state is known.
    """
    callback=getattr(game,"dice_events",None)
    if not callable(callback):
        return []
    answer=[]
    for move in reversed(moves):
        if len(answer)>=min(MAX_EVENTS,max(0,limit)):
            break
        revision=move["revision"]
        before=snapshots.get(revision-1)
        after=snapshots.get(revision)
        if before is None or after is None:
            continue
        try:
            event=_cached_game_dice(game,before,after,tuple(players),move["actor"],move["body"])
            if event:
                answer.append(_normalise(event,revision,move["actor"],game.key))
        except TypeError:
            # Some third-party game instances are unhashable; skip caching.
            try:
                event=callback(game.decode_state(before),game.decode_state(after),
                               tuple(players),move["actor"],move["body"])
                if event:
                    answer.append(_normalise(event,revision,move["actor"],game.key))
            except (ValueError,KeyError,TypeError,IndexError,OverflowError):
                continue
        except (ValueError,KeyError,IndexError,OverflowError):
            # No speculative roll history from corrupted, incomplete or old data.
            continue
    return answer


def describe_dice(event: dict, *, detail=True) -> str:
    """Terminal/Ragtime/Qt fallback using exactly the same shared record."""
    lines=[f"⚄  {event['actor']} · {event['title']} · R{event['revision']}"]
    if detail:
        omitted=event["total_rounds"]-len(event["rounds"])
        if omitted:
            lines.append(f"  … {omitted} earlier roll{'s' if omitted!=1 else ''} (showing last {len(event['rounds'])})")
        for i, round_ in enumerate(event["rounds"],1+omitted):
            label="  #"+str(i)+" "
            label+="  vs  ".join(f"{group['label']}: "+" ".join(str(v) for v in group["values"])
                                for group in round_["groups"])
            if round_["comparisons"]:
                label+="  ["+", ".join(f"{c['left']}>{c['right']}" if c["winner"]=="attacker"
                                         else f"{c['left']}≤{c['right']}" for c in round_["comparisons"])+"]"
            label+=f"  −{round_['losses']['attacker']} / −{round_['losses']['defender']}"
            lines.append(label)
    if event["summary"]:
        lines.append(event["summary"])
    return "\n".join(lines)
