"""Local-only Globus geography quiz: no on-air questions, clicks or turns.

One best *complete run* (game 19) enters the existing 0–1,000-point Arcade
scoreboard and consequently its short score-gossip postcard. Raw click
coordinates, guesses, questions and answer sequences are never broadcast.
"""
from __future__ import annotations

import json
import math
import random
import secrets
import statistics
import time
from dataclasses import dataclass
from importlib import resources

GAME_ID = 19
GAME_NAME = "Globus Geography"
ROUNDS = 10
# The hardest levels have the highest score ceiling in the same public scale.
# Scoring is deterministic and published; a prompt is always a target COUNTRY
# or DXCC entity reference point, including the "capital" hint mode.
MODES = {
    "country": ("Country name", .70),
    "capital": ("Capital city", .82),
    "prefix": ("Callsign prefix", .93),
    "dxcc": ("DXCC entity", 1.00),
}


@dataclass(frozen=True)
class Question:
    text: str
    answer: str
    lat: float
    lon: float
    mode: str


def _dataset():
    with resources.files("radio_arcade").joinpath("data/geo_challenge.json").open("r", encoding="utf8") as stream:
        return json.load(stream)


def question_pool(mode: str) -> tuple[Question, ...]:
    if mode not in MODES:
        raise ValueError("invalid geography difficulty")
    data = _dataset()
    if mode in ("country", "capital"):
        raw = data["countries"]
        pool = (Question(str(row["country"] if mode == "country" else row["capital"]),
                         str(row["country"]), float(row["lat"]), float(row["lon"]), mode)
                for row in raw)
    else:
        raw = data["entities"]
        pool = (Question(str(row["entity"] if mode == "dxcc" else row["prefix"]),
                         str(row["entity"]), float(row["lat"]), float(row["lon"]), mode)
                for row in raw)
    # Capital clues such as Georgetown/George Town, Kingston or Victoria are
    # ambiguous across countries; skip rather than score an unfair question.
    from collections import Counter
    questions = tuple(pool)
    normalized = lambda s: "".join(ch for ch in s.casefold() if ch.isalnum())
    counts = Counter(normalized(q.text) for q in questions)
    return tuple(q for q in questions if counts[normalized(q.text)] == 1 and
                 -90 <= q.lat <= 90 and -180 <= q.lon <= 180)


def distance_km(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    """Haversine distance from the clicked point to the target reference."""
    a, b = map(math.radians, (a_lat, b_lat))
    dl = math.radians(b_lon - a_lon)
    h = math.sin((b-a)/2)**2 + math.cos(a)*math.cos(b)*math.sin(dl/2)**2
    return 12742.0088 * math.asin(min(1.0, math.sqrt(max(0.0, h))))


def score_guess(mode: str, km: float, elapsed: float) -> tuple[int, int, int]:
    """Transparent non-binary score out of 100 per question.

    Perfect point + instant click yields difficulty's ceiling. Geographical
    accuracy falls smoothly with great-circle distance, while response time
    applies a separate ~25%-floor speed term. Thus a near miss scores too.
    """
    if mode not in MODES or not (math.isfinite(km) and math.isfinite(elapsed)) or km < 0 or elapsed < 0:
        raise ValueError("invalid geography score inputs")
    _, difficulty = MODES[mode]
    proximity = math.exp(-km / 2300.0)
    speed = .25 + .75 * math.exp(-elapsed / 22.0)
    # Show the two independent components so fast but inaccurate answers are
    # distinguishable from slow accurate answers. Units are percentages.
    spatial_pts = round(100 * proximity)
    speed_pts = round(100 * speed)
    points = min(100, max(0, round(100 * difficulty * proximity * speed)))
    return points, spatial_pts, speed_pts


class GeoChallenge:
    """10 local questions; only a finished run's personal best is persisted."""

    def __init__(self, store, callsign: str, *, clock=None, rng=None):
        self.store, self.callsign = store, callsign
        self.clock = clock or time.monotonic
        self.rng = rng or random.SystemRandom()
        self.mode = None
        self.questions: list[Question] = []
        self.index = 0
        self.phase = "menu"  # menu / question / feedback / finished
        self.started = None
        self.feedback = None
        self.responses = []
        self.session_id = None
        self.total = None
        self.saved = False

    def start(self, mode: str, *, rounds=ROUNDS) -> dict:
        if mode not in MODES or type(rounds) is not int or rounds < 1 or rounds > ROUNDS:
            raise ValueError("invalid quiz settings")
        pool = question_pool(mode)
        if len(pool) < rounds:
            raise ValueError("not enough unique geography clues")
        self.questions = self.rng.sample(pool, rounds)
        self.mode, self.index = mode, 0
        self.started, self.feedback = self.clock(), None
        self.responses, self.total, self.saved = [], None, False
        self.session_id = "GEO-" + secrets.token_hex(12)
        self.phase = "question"
        return self.status()

    def status(self) -> dict:
        current = self.questions[self.index] if self.questions else None
        return {
            "mode": self.mode, "difficulty": MODES[self.mode][0] if self.mode else None,
            "phase": self.phase, "round": self.index + 1 if current else 0,
            "rounds": len(self.questions),
            "prompt": current.text if current else None,
            "feedback": self.feedback, "points": sum(r["points"] for r in self.responses),
            "total": self.total, "saved": self.saved,
        }

    def answer(self, lat: float, lon: float) -> dict:
        if self.phase != "question":
            raise ValueError("answer not expected now")
        if (type(lat) not in (float, int) or type(lon) not in (float, int)
                or not math.isfinite(lat) or not math.isfinite(lon)
                or not -90 <= lat <= 90 or not -180 <= lon <= 180):
            raise ValueError("invalid Globus click coordinates")
        q = self.questions[self.index]
        elapsed = max(0., self.clock() - self.started)
        km = distance_km(lat, lon, q.lat, q.lon)
        pts, location, speed = score_guess(self.mode, km, elapsed)
        self.feedback = {
            "answer": q.answer, "target_lat": q.lat, "target_lon": q.lon,
            "guess_lat": float(lat), "guess_lon": float(lon),
            "distance_km": round(km, 1), "elapsed_s": round(elapsed, 1),
            "points": pts, "location": location, "speed": speed,
        }
        self.responses.append({"points": pts, "km": km, "seconds": elapsed})
        self.phase = "feedback"
        return self.status()

    def skip(self) -> dict:
        if self.phase != "question":
            raise ValueError("skip not expected now")
        q=self.questions[self.index]
        elapsed=max(0., self.clock()-self.started)
        self.feedback = {
            "answer": q.answer, "target_lat": q.lat, "target_lon": q.lon,
            "guess_lat": None, "guess_lon": None, "distance_km": None,
            "elapsed_s": round(elapsed,1), "points": 0, "location": 0, "speed": 0,
        }
        self.responses.append({"points":0,"km":None,"seconds":elapsed})
        self.phase="feedback"
        return self.status()

    def next(self) -> dict:
        if self.phase != "feedback":
            raise ValueError("finish current question first")
        if self.index + 1 < len(self.questions):
            self.index += 1
            self.started, self.feedback = self.clock(), None
            self.phase = "question"
        else:
            self.total = max(1, min(1000, round(1000 * sum(r["points"] for r in self.responses) /
                                            (100 * len(self.responses)))))
            self.phase = "finished"
            self._save()
        return self.status()

    def _save(self):
        if self.phase != "finished" or self.saved:
            return
        distances=[r["km"] for r in self.responses if r["km"] is not None]
        average_time=statistics.mean(r["seconds"] for r in self.responses)
        meta={"score":self.total,"result":"solo","mode":self.mode,
              "difficulty":MODES[self.mode][0],"rounds":len(self.responses),
              "hits":len(distances),"avg_km":round(statistics.mean(distances),1) if distances else None,
              "avg_seconds":round(average_time,1),
              "detail":f"{MODES[self.mode][0]} · {len(self.responses)} prompts"}
        # Version 2 scoreboard records personal bests and gossip sends the
        # highest completed run. Legacy cumulative score APIs are deliberately
        # NOT used: accumulating 10 solo games would misstate a best run.
        self.store.record_arcade_result(self.session_id,GAME_ID,{self.callsign:self.total},
                                        performance={self.callsign:meta})
        self.saved=True
