"""Concise, truthful CQ-on-air status for native and standalone clients."""

from __future__ import annotations


def cq_status(event: str, details: dict | None = None) -> str | None:
    data = details or {}
    if event == "rollcall_on_air":
        return "CQ transmitted · listening for Hands."
    if event == "rollcall_response":
        return "Hand heard from " + str(data.get("callsign") or "a station")
    if event == "rollcall_queued":
        why = data.get("why")
        after = data.get("after_s")
        if why == "budget":
            suffix = (" · about %ds remaining" % max(0, int(float(after) + .5))
                      if isinstance(after, (int, float)) and after > 0 else "")
            return "CQ not yet on air · waiting for plugin airtime budget" + suffix
        if why == "held":
            held = str(data.get("held") or "station hold").replace("_", " ")
            return "CQ not yet on air · Ragtime transmission held: " + held
        if why == "channel":
            return "CQ not yet on air · waiting for a free channel/Hands window"
        if why == "session":
            return "CQ not yet on air · Ragtime session is busy"
        return "CQ queued by Ragtime · not yet transmitted"
    if event == "rollcall_waiting":
        reason = str(data.get("reason") or "temporary refusal").replace("_", " ")
        after = data.get("after_s")
        suffix = (" · retry in about %ds" % int(float(after) + .5)
                  if isinstance(after, (int, float)) and after > 0 else "")
        return "CQ not transmitted · Ragtime refused: " + reason + suffix
    if event == "rollcall_finished":
        outcome = str(data.get("outcome") or "done")
        if outcome == "done":
            return "Hand window complete · select a player."
        if outcome == "hands_unavailable":
            return ("CQ NOT TRANSMITTED · Ragtime has not detected Data2G Hands "
                    "capability yet. It needs a REF from a decoded burst; "
                    "once one is received, call CQ again.")
        if outcome == "no_hands":
            return "CQ NOT TRANSMITTED · Ragtime Hands permission is unavailable."
        if outcome == "bad_hands":
            return "CQ NOT TRANSMITTED · Ragtime rejected the Hands parameters."
        if outcome == "retry_timeout":
            return "CQ NOT TRANSMITTED · Ragtime kept refusing the request for two minutes. Try again."
        if outcome == "retry_failed":
            return "CQ NOT TRANSMITTED · Ragtime could not requeue the CQ. Try again."
        return "CQ could not complete: " + outcome.replace("_", " ")
    return None
