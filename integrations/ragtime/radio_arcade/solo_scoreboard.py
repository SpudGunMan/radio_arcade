"""Common solo challenges display text; never generate RF or alter scores."""
from __future__ import annotations


def solo_challenge_lines(challenge: dict) -> tuple[str, str, str]:
    """Two callsign-attributed records plus an attainable score target."""
    own = challenge.get("personal_best")
    heard = challenge.get("heard_best")
    call = challenge.get("player") or "MY STATION"
    own_line = (f"Your best · {call}: {own['score']:,} / 1,000"
                if own else f"Your best · {call}: — (not played)")
    heard_line = (f"Best heard · {heard['player']}: {heard['score']:,} / 1,000"
                  if heard else "Best heard · — (no other station heard)")
    if heard is None:
        target = "Play a run and listen for other stations' bests."
    elif own is None:
        target = f"Score {min(1000, heard['score']+1):,} to beat {heard['player']}"
        if heard['score'] >= 1000:
            target = f"{heard['player']} has 1,000 · try to match the maximum"
    elif own["score"] > heard["score"]:
        target = f"You're ahead of {heard['player']} by {own['score']-heard['score']:,} points"
    elif own["score"] == heard["score"]:
        target = f"Tied with {heard['player']} · {own['score']:,} points"
    elif heard["score"] == 1000:
        target = f"{heard['player']} has 1,000 · try to match the maximum"
    else:
        target = f"{heard['score']-own['score']+1:,} more points to beat {heard['player']}"
    return own_line, heard_line, target
