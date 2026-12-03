"""Optional internet spot publishing; never transmits over the radio transport."""

from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


GAME_NAMES = {"tic-tac-toe": "Tic-Tac-Toe", "nim": "Nim", "open-word-tiles": "Open Word Tiles", "scrabble": "Open Word Tiles", "connect-four": "Connect Four"}


def build_spot(session: dict, callsign: str, frequency_khz: str, mode: str, note: str = "") -> dict:
    if not session.get("hosted") or session.get("coordinator") != callsign:
        raise ValueError("Only the dealer of a hosted table can spot that game")
    if session.get("status") not in ("lobby", "active"):
        raise ValueError("Only open or active hosted tables can be spotted")
    try:
        frequency = int(frequency_khz.strip())
    except (ValueError, AttributeError):
        raise ValueError("Enter a dial frequency in kHz") from None
    if not 1 <= frequency <= 3000000:
        raise ValueError("Frequency must be between 1 and 3,000,000 kHz")
    mode = mode.strip()
    note = note.strip()
    if len(mode) > 40 or len(note) > 240:
        raise ValueError("Mode or note is too long")
    return {"callsign": callsign, "frequency_khz": frequency,
            "game": GAME_NAMES.get(session["game"], "Other"),
            "mode": mode, "session": str(session["id"]),
            "note": note, "ttl_minutes": 60}


def post_spot(cluster_url: str, spot: dict) -> dict:
    parsed = urlsplit(cluster_url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Configure a valid HTTP(S) DX Cluster URL in Settings")
    endpoint = cluster_url.rstrip("/") + "/api/spots"
    req = Request(endpoint, data=json.dumps(spot).encode("utf-8"),
                  headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=8) as response:
            return json.load(response)
    except HTTPError as exc:
        try:
            message = json.load(exc).get("error", str(exc))
        except (ValueError, OSError):
            message = str(exc)
        raise ValueError(f"DX Cluster rejected spot: {message}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise ValueError(f"Cannot reach DX Cluster: {exc}") from exc


def build_score_report(store,reporter):
    """Prepare an explicit HTTP report; read-only, never keys the radio."""
    from .dx_world_scores import validate_report,MAX_REPORT
    entries=store.arcade_world_report_scores()
    report={"format":1,"scoring_version":2,"reporter":reporter,"scores":entries}
    # Validate in bounded batches; there is no total-game ceiling. A station
    # that has heard hundreds of callsigns must still be able to report all.
    for i in range(0,len(entries),MAX_REPORT):
        validate_report({**report,"scores":entries[i:i+MAX_REPORT]})
    if not entries:
        validate_report(report)
    return report


def post_score_report(cluster_url,report):
    """Post to the existing DX Cluster origin, using HTTPS off-loopback."""
    from .dx_world_scores import validate_report,MAX_BODY
    from .dx_world_scores import MAX_REPORT
    entries=report.get("scores",[])
    if not isinstance(entries,list) or not entries:
        raise ValueError("No Arcade bests available to report")
    for i in range(0,len(entries),MAX_REPORT):
        validate_report({**report,"scores":entries[i:i+MAX_REPORT]})
    parsed=urlsplit(cluster_url.strip())
    if (parsed.scheme!="https" and not
            (parsed.scheme=="http" and parsed.hostname in ("localhost","127.0.0.1","::1"))):
        raise ValueError("World scoreboard reports require HTTPS (except localhost)")
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Configure a valid DX Cluster URL in Settings")
    # Local bests/heard reports may exceed 128 across callsigns. Split only
    # the *internet* JSON upload; RF gossip remains an independent scheduler.
    accepted=received=0
    for i in range(0,len(entries),MAX_REPORT):
        chunk={**report,"scores":entries[i:i+MAX_REPORT]}
        blob=json.dumps(chunk,separators=(",",":")).encode("utf-8")
        if len(blob)>MAX_BODY:
            raise ValueError("Score report exceeds 32 KiB")
        request=Request(cluster_url.rstrip("/")+"/api/arcade/scores",data=blob,
                        headers={"Content-Type":"application/json"},method="POST")
        try:
            with urlopen(request,timeout=8) as response:
                data=json.load(response)
                if not isinstance(data,dict) or not data.get("ok"):
                    raise ValueError("DX Cluster did not confirm score report")
                accepted+=int(data.get("accepted",0))
                received+=len(chunk["scores"])
        except HTTPError as exc:
            try: message=json.load(exc).get("error",str(exc))
            except (OSError,ValueError):message=str(exc)
            raise ValueError(f"DX Cluster rejected scores: {message}") from exc
        except (URLError,TimeoutError,OSError) as exc:
            raise ValueError(f"Cannot reach DX Cluster scoreboard: {exc}") from exc
    return {"ok":True,"accepted":accepted,"received":received,"unverified":True}
