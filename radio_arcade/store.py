"""Local durable state for games, chat, and the radio outbox."""

from __future__ import annotations

import json
import os
from pathlib import Path
import random
import sqlite3
import threading
import time
from typing import Any


def default_data_dir() -> Path:
    override = os.environ.get("RADIO_ARCADE_HOME")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RadioArcade"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "radio-arcade"


class SessionStore:
    @staticmethod
    def default_observer_path() -> Path:
        return default_data_dir() / "observer.sqlite3"

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else default_data_dir() / "radio-arcade.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self._lock:
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sessions(
                    id TEXT PRIMARY KEY, game_id INTEGER NOT NULL, coordinator TEXT NOT NULL,
                    players TEXT NOT NULL, invited TEXT NOT NULL, status TEXT NOT NULL,
                    revision INTEGER NOT NULL, sequence INTEGER NOT NULL, state BLOB,
                    pending_action BLOB, chat_sequence INTEGER NOT NULL DEFAULT 0,
                    opaque_sequence INTEGER NOT NULL DEFAULT 0,
                    last_actor TEXT, last_action BLOB,
                    sync_at REAL NOT NULL DEFAULT 0,
                    sync_requested_at REAL NOT NULL DEFAULT 0,
                    updated REAL NOT NULL, error TEXT NOT NULL DEFAULT '',
                    hosted INTEGER NOT NULL DEFAULT 0,
                    game_options TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS outbox(
                    session TEXT NOT NULL, target TEXT NOT NULL, kind INTEGER NOT NULL,
                    sequence INTEGER NOT NULL, frame BLOB NOT NULL, attempts INTEGER NOT NULL,
                    next_at REAL NOT NULL, error TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY(session,target,kind,sequence)
                );
                CREATE TABLE IF NOT EXISTS chat(
                    session TEXT NOT NULL, sender TEXT NOT NULL, sequence INTEGER NOT NULL,
                    body TEXT NOT NULL, delivery TEXT NOT NULL,
                    created REAL NOT NULL,
                    PRIMARY KEY(session,sender,sequence)
                );
                CREATE TABLE IF NOT EXISTS opaque_states(
                    session TEXT NOT NULL, sender TEXT NOT NULL, sequence INTEGER NOT NULL,
                    body BLOB NOT NULL, delivery TEXT NOT NULL, created REAL NOT NULL,
                    PRIMARY KEY(session,sender,sequence)
                );
                CREATE TABLE IF NOT EXISTS cancelled_invites(
                    session TEXT NOT NULL, target TEXT NOT NULL,
                    PRIMARY KEY(session, target)
                );
                CREATE TABLE IF NOT EXISTS pico8_actions(
                    session TEXT NOT NULL, revision INTEGER NOT NULL,
                    actor TEXT NOT NULL, body BLOB NOT NULL,
                    PRIMARY KEY(session, revision)
                );
                CREATE TABLE IF NOT EXISTS state_history(
                    session TEXT NOT NULL, revision INTEGER NOT NULL,
                    state BLOB NOT NULL, PRIMARY KEY(session, revision)
                );
                CREATE TABLE IF NOT EXISTS archived_sessions(
                    session TEXT PRIMARY KEY, archived_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hidden_sessions(
                    session TEXT PRIMARY KEY, hidden_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS move_history(
                    session TEXT NOT NULL, revision INTEGER NOT NULL,
                    actor TEXT NOT NULL, body BLOB NOT NULL,
                    PRIMARY KEY(session,revision)
                );
                CREATE TABLE IF NOT EXISTS private_game_data(
                    session TEXT PRIMARY KEY, data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS arcade_score_results(
                    session TEXT NOT NULL, player TEXT NOT NULL,
                    game_id INTEGER NOT NULL, points INTEGER NOT NULL,
                    PRIMARY KEY(session,player)
                );
                CREATE TABLE IF NOT EXISTS arcade_high_scores(
                    player TEXT NOT NULL, game_id INTEGER NOT NULL,
                    score INTEGER NOT NULL, source TEXT NOT NULL,
                    updated REAL NOT NULL,
                    PRIMARY KEY(player,game_id)
                );
                CREATE TABLE IF NOT EXISTS arcade_performance_results(
                    session TEXT NOT NULL, player TEXT NOT NULL,
                    game_id INTEGER NOT NULL, score INTEGER NOT NULL,
                    metrics TEXT NOT NULL,
                    PRIMARY KEY(session,player)
                );
                CREATE TABLE IF NOT EXISTS arcade_personal_bests(
                    player TEXT NOT NULL, game_id INTEGER NOT NULL,
                    score INTEGER NOT NULL, source TEXT NOT NULL,
                    updated REAL NOT NULL, metrics TEXT NOT NULL DEFAULT '{}',
                    PRIMARY KEY(player,game_id)
                );
                CREATE TABLE IF NOT EXISTS arcade_gossip_rotation(
                    key TEXT PRIMARY KEY, offset INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS wayfarer_local(
                    session TEXT NOT NULL, actor TEXT NOT NULL,
                    position INTEGER NOT NULL DEFAULT 0,
                    events TEXT NOT NULL DEFAULT '[]',
                    feedback TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY(session, actor)
                );
                CREATE TABLE IF NOT EXISTS wayfarer_visits(
                    session TEXT NOT NULL, actor TEXT NOT NULL, room INTEGER NOT NULL,
                    confirmed INTEGER NOT NULL DEFAULT 0, seen_at REAL NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY(session, actor, room)
                );
            """)
            columns = {row["name"] for row in self.db.execute("PRAGMA table_info(sessions)")}
            if "opaque_sequence" not in columns:
                self.db.execute("ALTER TABLE sessions ADD COLUMN opaque_sequence INTEGER NOT NULL DEFAULT 0")
            if "last_actor" not in columns:
                self.db.execute("ALTER TABLE sessions ADD COLUMN last_actor TEXT")
            if "last_action" not in columns:
                self.db.execute("ALTER TABLE sessions ADD COLUMN last_action BLOB")
            if "hosted" not in columns:
                self.db.execute("ALTER TABLE sessions ADD COLUMN hosted INTEGER NOT NULL DEFAULT 0")
            if "game_options" not in columns:
                self.db.execute("ALTER TABLE sessions ADD COLUMN game_options TEXT NOT NULL DEFAULT '{}'")
            if "sync_at" not in columns:
                self.db.execute("ALTER TABLE sessions ADD COLUMN sync_at REAL NOT NULL DEFAULT 0")
            if "sync_requested_at" not in columns:
                self.db.execute("ALTER TABLE sessions ADD COLUMN sync_requested_at REAL NOT NULL DEFAULT 0")

    def record_arcade_result(self, session: str, game_id: int, awards: dict[str, int],
                             *, performance: dict[str,dict] | None = None) -> int:
        """Each completed table contributes once per participant, even after restart."""
        from .score_gossip import MAX_POINTS
        inserted = 0
        with self._lock, self.db:
            for player, points in awards.items():
                if performance and player in performance:
                    record=performance[player]
                    points_now=int(record["score"])
                    if not 0 <= points_now <= 1000:raise ValueError("invalid performance points")
                    self.db.execute("INSERT OR IGNORE INTO arcade_performance_results VALUES (?,?,?,?,?)",
                                    (session,player,game_id,points_now,json.dumps(record,sort_keys=True)))
                    current_best=self.db.execute(
                        "SELECT score,source FROM arcade_personal_bests WHERE player=? AND game_id=?",
                        (player,game_id)).fetchone()
                    if (current_best is None or points_now>current_best["score"] or
                        (points_now==current_best["score"] and current_best["source"]=="gossip")):
                        self.db.execute("""INSERT INTO arcade_personal_bests VALUES(?,?,?,?,?,?)
                           ON CONFLICT(player,game_id) DO UPDATE SET score=excluded.score,
                           source=excluded.source,updated=excluded.updated,metrics=excluded.metrics""",
                           (player,game_id,points_now,"witnessed",time.time(),json.dumps(record,sort_keys=True)))
                cur = self.db.execute("INSERT OR IGNORE INTO arcade_score_results VALUES(?,?,?,?)",
                                      (session, player, game_id, points))
                if not cur.rowcount:
                    continue
                inserted += 1
                score = min(MAX_POINTS, self.db.execute(
                    "SELECT COALESCE(SUM(points),0) FROM arcade_score_results WHERE player=? AND game_id=?",
                    (player,game_id)).fetchone()[0])
                current = self.db.execute("SELECT score,source FROM arcade_high_scores WHERE player=? AND game_id=?",
                                          (player,game_id)).fetchone()
                if current is None or score > current["score"] or (score == current["score"] and current["source"] == "gossip"):
                    self.db.execute("""INSERT INTO arcade_high_scores VALUES(?,?,?,?,?)
                      ON CONFLICT(player,game_id) DO UPDATE SET score=excluded.score,
                      source=excluded.source,updated=excluded.updated""",
                      (player,game_id,score,"witnessed",time.time()))
        return inserted

    def hear_arcade_scores(self, player: str, entries: list[tuple[int,int]], *, version=1) -> int:
        """Unverified claims never decrease a previously stored score."""
        added=0
        with self._lock,self.db:
            if version not in (1,2):raise ValueError("unsupported score gossip version")
            for game_id,score in entries:
                if version==2:
                    if not 1<=score<=1000:raise ValueError("invalid best-run points")
                    current=self.db.execute(
                        "SELECT score FROM arcade_personal_bests WHERE player=? AND game_id=?",
                        (player,game_id)).fetchone()
                    if current is None or score>current["score"]:
                        self.db.execute("""INSERT INTO arcade_personal_bests VALUES (?,?,?,?,?,?)
                            ON CONFLICT(player,game_id) DO UPDATE SET score=excluded.score,
                              source=excluded.source,updated=excluded.updated,metrics=excluded.metrics""",
                            (player,game_id,score,"gossip",time.time(),"{}"))
                        added+=1
                    continue
                current = self.db.execute("SELECT score FROM arcade_high_scores WHERE player=? AND game_id=?",
                                          (player,game_id)).fetchone()
                if current is None or score > current["score"]:
                    self.db.execute("""INSERT INTO arcade_high_scores VALUES(?,?,?,?,?)
                      ON CONFLICT(player,game_id) DO UPDATE SET score=excluded.score,
                      source=excluded.source,updated=excluded.updated""",
                      (player,game_id,score,"gossip",time.time()))
                    added+=1
        return added

    def arcade_world_report_scores(self) -> list[dict]:
        """All v2 personal bests, retaining their original player callsign."""
        with self._lock:
            rows=self.db.execute("""SELECT player,game_id,score,source
                FROM arcade_personal_bests ORDER BY game_id,score DESC,player""").fetchall()
        return [{"player":row["player"],"game_id":int(row["game_id"]),
                 "score":int(row["score"]),"source":row["source"]}
                for row in rows]

    def arcade_leaderboard(self, limit: int=100) -> list[dict]:
        """Performance bests first, with legacy career totals clearly labeled.

        Never pretend a legacy cumulative 50,000 and a new 900-point single
        match are the same metric. Retain old installations and gossip intact.
        """
        with self._lock:
            best=self.db.execute("""SELECT player,game_id,score,source,updated,metrics
                FROM arcade_personal_bests ORDER BY score DESC,player,game_id LIMIT ?""",
                (min(max(limit,1),500),)).fetchall()
            rows=[{**dict(r),"metrics":json.loads(r["metrics"]),"scoring_version":2} for r in best]
            remaining=max(0,limit-len(rows))
            if remaining:
                legacy=self.db.execute("""SELECT player,game_id,score,source,updated FROM arcade_high_scores
                    WHERE NOT EXISTS(SELECT 1 FROM arcade_personal_bests b
                        WHERE b.player=arcade_high_scores.player AND b.game_id=arcade_high_scores.game_id)
                    ORDER BY score DESC,player,game_id LIMIT ?""",(remaining,)).fetchall()
                rows.extend([{**dict(r),"scoring_version":1,"metrics":{}} for r in legacy])
        return rows[:limit]

    def arcade_solo_challenges(self, callsign: str, *, solo_game_ids=()) -> list[dict]:
        """For each solo game, own witnessed best versus highest *other* call.

        Every record retains its actual station callsign. Heard scores are
        unverified local gossip claims; never reassign a remote claim to the
        viewer, or claim a third party's score as our own. Include known solo
        games with no results so players see a challenge from day one.
        Results for future solo games are discovered from stored run metrics.
        """
        known = set(solo_game_ids)
        with self._lock:
            rows = self.db.execute("""SELECT player,game_id,score,source,updated,metrics
                FROM arcade_personal_bests ORDER BY game_id,score DESC,player""").fetchall()
        # Infer all newly introduced solo IDs *before* selecting the best
        # other-station score. A higher gossip claim has no metrics and may
        # sort ahead of a local run that identifies the game as solo.
        records = []
        for row in rows:
            raw = dict(row)
            try:
                metrics = json.loads(raw["metrics"])
            except (ValueError, TypeError):
                metrics = {}
            game_id = int(raw["game_id"])
            if isinstance(metrics, dict) and (
                    metrics.get("result") == "solo" or metrics.get("solo") is True):
                known.add(game_id)
            records.append((raw, metrics if isinstance(metrics, dict) else {}))
        games = {int(game_id): {"game_id": int(game_id),
                                 "personal_best": None, "heard_best": None}
                 for game_id in known}
        for raw, metrics in records:
            game_id = int(raw["game_id"])
            if game_id not in known:
                continue
            group = games.setdefault(game_id, {"game_id": game_id,
                                                "personal_best": None, "heard_best": None})
            best = {"player": raw["player"], "score": int(raw["score"]),
                    "source": raw["source"],
                    "metrics": metrics if isinstance(metrics, dict) else {}}
            if raw["player"] == callsign:
                if raw["source"] == "witnessed":
                    group["personal_best"] = best
            elif group["heard_best"] is None:
                # The query is score-descending and then callsign ascending.
                group["heard_best"] = best
        for group in games.values():
            own = group["personal_best"]
            other = group["heard_best"]
            group["points_to_beat"] = (max(0, other["score"] -
                                           (own["score"] if own else 0) + 1)
                                       if other else None)
            group["player"] = callsign
        return [games[game_id] for game_id in sorted(games)]

    def has_arcade_outgoing(self, session: str | None = None, target: str | None = None) -> bool:
        """Read-only; checking gossip eligibility must not consume retries."""
        clauses = [f"attempts < {self._retry_limit_sql()}"]
        params: list[Any] = []
        if session is not None:
            clauses.append("session=?")
            params.append(session)
        if target is not None:
            clauses.append("target=?")
            params.append(target.upper())
        with self._lock:
            return self.db.execute(f"SELECT EXISTS(SELECT 1 FROM outbox WHERE {' AND '.join(clauses)})", params).fetchone()[0] != 0

    def load_arcade_gossip_rotation(self) -> tuple[int, int, dict[str, int]]:
        """Resume round-robin offsets after an app restart."""
        with self._lock:
            rows=self.db.execute("SELECT key,offset FROM arcade_gossip_rotation").fetchall()
        data={row["key"]:int(row["offset"]) for row in rows}
        return (data.get("@origin",0),data.get("@solo",0),
                {key[5:]:offset for key,offset in data.items() if key.startswith("call:")})

    def save_arcade_gossip_rotation(self, origin: str, *, next_origin: int,
                                    next_game: int, next_solo: int) -> None:
        """One atomic local cursor update after a successful postcard."""
        with self._lock,self.db:
            self.db.executemany("""INSERT INTO arcade_gossip_rotation(key,offset)
                VALUES (?,?) ON CONFLICT(key) DO UPDATE SET offset=excluded.offset""",
                (("@origin",next_origin),("@solo",next_solo),
                 ("call:"+origin,next_game)))

    def arcade_gossip_origins(self) -> list[str]:
        with self._lock:
            rows=self.db.execute("""SELECT player FROM arcade_personal_bests
                UNION SELECT player FROM arcade_high_scores ORDER BY player""").fetchall()
        return [row[0] for row in rows]

    def arcade_solo_bests_for(self, player: str, *, solo_game_ids=()) -> list[tuple[int,int]]:
        """Only this station's locally witnessed single-player best results.

        A solo run can live outside the normal game registry (e.g., Globus
        Geography) or inside a registered game with a 1-player session.
        Gossip rumors are NEVER reattributed as a local solo result.
        """
        fixed_ids=set(solo_game_ids)
        with self._lock:
            rows=self.db.execute("""SELECT game_id,score,metrics FROM arcade_personal_bests
                WHERE player=? AND source='witnessed' ORDER BY game_id""",(player,)).fetchall()
        result=[]
        for row in rows:
            try:meta=json.loads(row["metrics"])
            except (ValueError,TypeError):meta={}
            if (isinstance(meta,dict) and
                    (meta.get("result")=="solo" or meta.get("solo") is True or
                     row["game_id"] in fixed_ids) and
                    1<=int(row["score"])<=1000):
                result.append((int(row["game_id"]),int(row["score"])))
        return result

    def arcade_top_for(self, player: str, limit: int=4) -> list[tuple[int,int]]:
        return self.arcade_gossip_top_for(player,limit)[0]

    def arcade_gossip_all_for(self, player: str, *, exclude_game_ids=()):
        """Every score eligible for relay, including lower-ranked solo games.

        The original callsign stays attached by the gossip packet's origin;
        this method never converts a heard score into a local solo score.
        Preserve the existing v2-best-run versus v1-legacy priority.
        """
        excluded=set(exclude_game_ids)
        with self._lock:
            rows=self.db.execute("""SELECT game_id,score FROM arcade_personal_bests
                WHERE player=? ORDER BY score DESC,game_id""",(player,)).fetchall()
            version=2
            if not rows:
                rows=self.db.execute("""SELECT game_id,score FROM arcade_high_scores
                    WHERE player=? ORDER BY score DESC,game_id""",(player,)).fetchall()
                version=1
        return [(int(r[0]),int(r[1])) for r in rows if r[0] not in excluded],version

    def arcade_gossip_top_for(self,player: str,limit=4,*,exclude_game_ids=()):
        """Legacy top-score reader, retained for callers and UI compatibility."""
        rows,version=self.arcade_gossip_all_for(player,exclude_game_ids=exclude_game_ids)
        return rows[:max(0,min(limit,4))],version

    def load_wayfarer_local(self, session: str, actor: str) -> dict[str, Any]:
        with self._lock:
            row = self.db.execute("SELECT position,events,feedback FROM wayfarer_local WHERE session=? AND actor=?",
                                  (session,actor)).fetchone()
        if row is None:
            return {"position": 0, "events": [], "feedback": ""}
        return {"position": int(row["position"]), "events": [tuple(x) for x in json.loads(row["events"])],
                "feedback": row["feedback"]}

    def save_wayfarer_local(self, session: str, actor: str, position: int, events,
                            visited=(), feedback: str = "") -> None:
        if type(position) is not int or not 0 <= position < 256:
            raise ValueError("invalid local position")
        events = [tuple(item) for item in events]
        if len(events) > 256 or any(len(item) != 2 or type(item[0]) is not int or
                                     type(item[1]) is not int or not 0 <= item[0] <= 2 or
                                     not 0 <= item[1] < 256 for item in events):
            raise ValueError("invalid pending events")
        rooms = sorted(set(visited))
        if any(type(room) is not int or not 0 <= room < 256 for room in rooms):
            raise ValueError("invalid visited room")
        with self._lock, self.db:
            self.db.execute("""INSERT INTO wayfarer_local(session,actor,position,events,feedback)
                VALUES(?,?,?,?,?) ON CONFLICT(session,actor) DO UPDATE SET
                position=excluded.position, events=excluded.events, feedback=excluded.feedback""",
                (session,actor,position,json.dumps(events,separators=(",", ":")),feedback))
            self.db.executemany("""INSERT OR IGNORE INTO wayfarer_visits
                (session,actor,room,confirmed,seen_at) VALUES(?,?,?,0,?)""",
                ((session,actor,room,time.time()) for room in rooms))

    def finish_wayfarer_checkin(self, session: str, actor: str, action: bytes,
                                feedback: str = "") -> None:
        """Discard only the confirmed prefix. Never discard later offline work."""
        accepted = [tuple(action[i:i+2]) for i in range(1,len(action),2)]
        with self._lock, self.db:
            row = self.db.execute("SELECT events FROM wayfarer_local WHERE session=? AND actor=?",
                                  (session,actor)).fetchone()
            if row is None: return
            queued = [tuple(item) for item in json.loads(row["events"])]
            if queued[:len(accepted)] != accepted:
                return  # stale/reordered: preserve events for user reconciliation
            new_events = queued[len(accepted):]
            self.db.execute("UPDATE wayfarer_local SET events=?,feedback=? WHERE session=? AND actor=?",
                            (json.dumps(new_events,separators=(",", ":")),feedback,session,actor))

    def record_wayfarer_visits(self, session: str, actor: str, rooms, confirmed: bool = False) -> None:
        """Record local observations only; these rows are NEVER sent over RF."""
        unique = sorted(set(rooms))
        if any(type(room) is not int or not 0 <= room < 256 for room in unique):
            raise ValueError("invalid visited room")
        # Idempotent writes: session() and paint() may be called frequently.
        # Avoid writing to SQLite on every read/idle redraw.
        with self._lock, self.db:
            self.db.executemany("""INSERT OR IGNORE INTO wayfarer_visits
                (session,actor,room,confirmed,seen_at) VALUES(?,?,?,?,?)""",
                ((session, actor, room, int(confirmed), time.time()) for room in unique))
            if confirmed:
                self.db.executemany("""UPDATE wayfarer_visits SET confirmed=1
                    WHERE session=? AND actor=? AND room=? AND confirmed=0""",
                    ((session, actor, room) for room in unique))

    def wayfarer_journal(self, session: str, actor: str) -> dict[str, Any]:
        with self._lock:
            rows = self.db.execute("""SELECT room,confirmed,seen_at,note FROM wayfarer_visits
                WHERE session=? AND actor=? ORDER BY seen_at DESC,room LIMIT 256""", (session, actor)).fetchall()
        return {"explored": len(rows), "confirmed": sum(bool(r["confirmed"]) for r in rows),
                "rooms": [int(r["room"]) for r in rows],
                "recent": [{"room": int(r["room"]), "confirmed": bool(r["confirmed"]),
                            "note": r["note"]} for r in rows[:8]]}

    def note_wayfarer_room(self, session: str, actor: str, room: int, note: str) -> None:
        if type(room) is not int or not 0 <= room < 256 or not isinstance(note, str) or len(note) > 200:
            raise ValueError("room note must have at most 200 characters")
        self.record_wayfarer_visits(session, actor, [room])
        with self._lock, self.db:
            self.db.execute("""UPDATE wayfarer_visits SET note=?
                WHERE session=? AND actor=? AND room=?""", (note, session, actor, room))

    def save_session(self, session: dict[str, Any]) -> None:
        with self._lock, self.db:
            self.db.execute("""INSERT INTO sessions
                (id,game_id,coordinator,players,invited,status,revision,sequence,state,pending_action,chat_sequence,opaque_sequence,last_actor,last_action,sync_at,sync_requested_at,updated,error,hosted,game_options)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                game_id=excluded.game_id,coordinator=excluded.coordinator,players=excluded.players,
                invited=excluded.invited,status=excluded.status,revision=excluded.revision,
                sequence=excluded.sequence,state=excluded.state,pending_action=excluded.pending_action,
                chat_sequence=excluded.chat_sequence,opaque_sequence=excluded.opaque_sequence,
                last_actor=excluded.last_actor,last_action=excluded.last_action,sync_at=excluded.sync_at,
                sync_requested_at=excluded.sync_requested_at,
                updated=excluded.updated,error=excluded.error,hosted=excluded.hosted,
                game_options=excluded.game_options""",
                (session["id"], session["game_id"], session["coordinator"], json.dumps(session["players"]),
                 json.dumps(session["invited"]), session["status"], session["revision"], session["sequence"],
                 session["state"], session["pending_action"], session.get("chat_sequence", 0),
                 session.get("opaque_sequence", 0),
                 session.get("last_actor"), session.get("last_action"), session.get("sync_at", 0),
                 session.get("sync_requested_at", 0),
                 time.time(), session.get("error", ""), int(session.get("hosted", False)),
                 json.dumps(session.get("game_options", {}), separators=(",", ":"))))

            if session.get("state") is not None:
                self.db.execute("INSERT OR IGNORE INTO state_history VALUES(?,?,?)",
                                (session["id"],session["revision"],session["state"]))

            if session.get("revision",0)>0 and session.get("last_actor") and session.get("last_action") is not None:
                self.db.execute("INSERT OR IGNORE INTO move_history VALUES(?,?,?,?)",
                                (session["id"],session["revision"],session["last_actor"],session["last_action"]))

    def set_archived(self, session: str, archived: bool) -> None:
        with self._lock, self.db:
            if archived:
                if self.db.execute("SELECT 1 FROM sessions WHERE id=?", (session,)).fetchone() is None:
                    raise ValueError("game no longer exists")
                self.db.execute("INSERT OR REPLACE INTO archived_sessions VALUES(?,?)",
                                (session, time.time()))
            else:
                self.db.execute("DELETE FROM archived_sessions WHERE session=?", (session,))

    def archived_ids(self) -> set[str]:
        with self._lock:
            return {r[0] for r in self.db.execute("SELECT session FROM archived_sessions")}

    def is_archived(self, session: str) -> bool:
        with self._lock:
            return self.db.execute("SELECT 1 FROM archived_sessions WHERE session=?",
                                   (session,)).fetchone() is not None

    def set_hidden(self, session: str, hidden: bool) -> None:
        """Presentation-only, persisted independently from completed archives."""
        with self._lock, self.db:
            if hidden:
                if self.db.execute("SELECT 1 FROM sessions WHERE id=?", (session,)).fetchone() is None:
                    raise ValueError("game no longer exists")
                self.db.execute("INSERT OR REPLACE INTO hidden_sessions VALUES(?,?)",
                                (session, time.time()))
            else:
                self.db.execute("DELETE FROM hidden_sessions WHERE session=?", (session,))

    def hidden_ids(self) -> set[str]:
        with self._lock:
            return {row[0] for row in self.db.execute("SELECT session FROM hidden_sessions")}

    def is_hidden(self, session: str) -> bool:
        with self._lock:
            return self.db.execute("SELECT 1 FROM hidden_sessions WHERE session=?",
                                   (session,)).fetchone() is not None

    def state_history(self, session: str, since: int | None = None) -> list[dict]:
        with self._lock:
            if since is None:
                rows=self.db.execute("SELECT revision,state FROM state_history WHERE session=? ORDER BY revision",
                                     (session,)).fetchall()
            else:
                rows=self.db.execute("SELECT revision,state FROM state_history WHERE session=? AND revision>=? ORDER BY revision",
                                     (session,max(0,int(since)))).fetchall()
        return [dict(revision=int(r["revision"]),state=bytes(r["state"])) for r in rows]

    def move_history(self, session: str, limit: int | None = None) -> list[dict]:
        with self._lock:
            if limit is None:
                rows=self.db.execute("SELECT revision,actor,body FROM move_history WHERE session=? ORDER BY revision",(session,)).fetchall()
            else:
                rows=self.db.execute("SELECT revision,actor,body FROM move_history WHERE session=? ORDER BY revision DESC LIMIT ?",
                                     (session,max(1,int(limit)))).fetchall()
        return [dict(revision=r["revision"],actor=r["actor"],body=bytes(r["body"])) for r in sorted(rows,key=lambda x:x["revision"])]

    @staticmethod
    def _session(row: sqlite3.Row) -> dict[str, Any]:
        return {"id": row["id"], "game_id": row["game_id"], "coordinator": row["coordinator"],
                "players": json.loads(row["players"]), "invited": json.loads(row["invited"]),
                "status": row["status"], "revision": row["revision"], "sequence": row["sequence"],
                "state": bytes(row["state"]) if row["state"] is not None else None,
                "pending_action": bytes(row["pending_action"]) if row["pending_action"] is not None else None,
                "chat_sequence": row["chat_sequence"], "opaque_sequence": row["opaque_sequence"],
                "last_actor": row["last_actor"],
                "last_action": bytes(row["last_action"]) if row["last_action"] is not None else None,
                "sync_at": row["sync_at"],
                "sync_requested_at": row["sync_requested_at"],
                "updated": row["updated"], "error": row["error"], "hosted": bool(row["hosted"]),
                "game_options": json.loads(row["game_options"])}

    def load_sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM sessions ORDER BY updated DESC").fetchall()
        return [self._session(row) for row in rows]

    def save_private_game_data(self, session: str, data: dict[str, Any]) -> None:
        with self._lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO private_game_data VALUES(?,?)",
                            (session, json.dumps(data, separators=(",", ":"))))

    def load_private_game_data(self, session: str) -> dict[str, Any]:
        with self._lock:
            row = self.db.execute("SELECT data FROM private_game_data WHERE session=?", (session,)).fetchone()
        return json.loads(row["data"]) if row else {}

    def save_outgoing(self, session: str, target: str, kind: int, sequence: int, frame: bytes,
                      *, initial_delay: float = 3.0) -> None:
        with self._lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO outbox VALUES(?,?,?,?,?,?,?,?)",
                            (session, target, kind, sequence, frame, 1, time.time() + max(1.0, initial_delay), ""))

    @staticmethod
    def _retry_limit_sql() -> str:
        # Invitations and cancellations become stale quickly and should not
        # keep prompting the channel long after the station has moved on.
        return "CASE WHEN kind IN (1, 13) THEN 2 ELSE 12 END"

    def due_outgoing(self, now: float | None = None, target: str | None = None) -> list[dict[str, Any]]:
        now = time.time() if now is None else now
        with self._lock, self.db:
            if target is None:
                rows = self.db.execute(f"SELECT * FROM outbox WHERE next_at<=? AND attempts<{self._retry_limit_sql()}", (now,)).fetchall()
            else:
                rows = self.db.execute(f"SELECT * FROM outbox WHERE next_at<=? AND attempts<{self._retry_limit_sql()} AND target=?",
                                       (now, target.upper())).fetchall()
            for row in rows:
                attempts = row["attempts"] + 1
                delay = min(300, 2 ** min(attempts, 8)) * random.uniform(0.85, 1.15)
                self.db.execute("UPDATE outbox SET attempts=?,next_at=? WHERE session=? AND target=? AND kind=? AND sequence=?",
                                (attempts, now + delay, row["session"], row["target"], row["kind"], row["sequence"]))
        return [{"session": row["session"], "target": row["target"], "kind": row["kind"],
                 "sequence": row["sequence"], "frame": bytes(row["frame"]), "attempts": row["attempts"] + 1}
                for row in rows]

    def defer_outgoing_failure(self, session: str, target: str, kind: int, sequence: int,
                               delay: float = 5.0) -> None:
        """Undo a failed local send attempt so socket/queue errors don't burn retry budget."""
        with self._lock, self.db:
            self.db.execute(
                "UPDATE outbox SET attempts=MAX(1, attempts-1), next_at=? WHERE session=? AND target=? AND kind=? AND sequence=?",
                (time.time() + max(0.5, delay), session, target, kind, sequence))

    def enforce_retry_floor(self, session: str, target: str, kind: int, sequence: int,
                            attempts: int, min_delay: float) -> None:
        """Ensure slow-mode retries respect both exponential backoff and transport TX time."""
        delay = max(min_delay, min(300.0, 2 ** min(attempts, 8))) * random.uniform(0.85, 1.15)
        with self._lock, self.db:
            self.db.execute(
                "UPDATE outbox SET next_at=MAX(next_at, ?) WHERE session=? AND target=? AND kind=? AND sequence=?",
                (time.time() + delay, session, target, kind, sequence))

    def failed_outgoing(self, session=None) -> list[dict[str, Any]]:
        with self._lock:
            sql=f"SELECT session,target,kind,sequence FROM outbox WHERE attempts>={self._retry_limit_sql()}"
            rows = self.db.execute(sql+(" AND session=?" if session is not None else ""),
                                   (session,) if session is not None else ()).fetchall()
        return [dict(row) for row in rows]

    def resume_outgoing(self, target: str | None = None) -> None:
        """Retry eligible retained packets promptly without resetting their limits."""
        with self._lock, self.db:
            if target is None:
                self.db.execute(f"UPDATE outbox SET next_at=? WHERE attempts<{self._retry_limit_sql()}", (time.time(),))
            else:
                self.db.execute(f"UPDATE outbox SET next_at=? WHERE target=? AND attempts<{self._retry_limit_sql()}",
                                (time.time(), target))

    def upgrade_v3_outbox(self) -> None:
        """Migrate queued legacy full headers without changing game payloads."""
        from .wire import migrate_legacy_full_frame
        with self._lock, self.db:
            for row in self.db.execute("SELECT session,target,kind,sequence,frame FROM outbox").fetchall():
                frame = bytes(row["frame"])
                if len(frame) < 2 or frame[1] not in (3, 4, 5):
                    continue
                upgraded = migrate_legacy_full_frame(frame)
                self.db.execute("UPDATE outbox SET frame=? WHERE session=? AND target=? AND kind=? AND sequence=?",
                                (upgraded, row["session"], row["target"], row["kind"], row["sequence"]))

    def count_outgoing(self, session: str, kind: int, sequence: int) -> int:
        with self._lock:
            row = self.db.execute("SELECT COUNT(*) AS n FROM outbox WHERE session=? AND kind=? AND sequence=?",
                                  (session, kind, sequence)).fetchone()
        return int(row["n"])

    def has_outgoing(self, session, target, kind, sequence):
        with self._lock:
            return self.db.execute("SELECT 1 FROM outbox WHERE session=? AND target=? AND kind=? AND sequence=?",
                                   (session,target,kind,sequence)).fetchone() is not None

    def outgoing_retry_active(self, session, target, kind, sequence):
        with self._lock:
            return self.db.execute(f"SELECT 1 FROM outbox WHERE session=? AND target=? AND kind=? AND sequence=? AND attempts<{self._retry_limit_sql()}",
                                   (session,target,kind,sequence)).fetchone() is not None

    def outgoing_retry_exhausted(self, session, target, kind, sequence, now=None):
        """Allow the final retry its response window before escalating."""
        now=time.time() if now is None else now
        with self._lock:
            return self.db.execute(f"SELECT 1 FROM outbox WHERE session=? AND target=? AND kind=? AND sequence=? AND attempts>={self._retry_limit_sql()} AND next_at<=?",
                                   (session,target,kind,sequence,now)).fetchone() is not None

    def retire_confirmed_turns(self, session, target, kind, sequence):
        with self._lock,self.db:
            self.db.execute("DELETE FROM outbox WHERE session=? AND target=? AND kind=? AND sequence<=?",
                            (session,target,kind,sequence))

    def acknowledge(self, session: str, target: str, kind: int, sequence: int) -> bool:
        with self._lock, self.db:
            cursor = self.db.execute("DELETE FROM outbox WHERE session=? AND target=? AND kind=? AND sequence=?",
                                     (session, target, kind, sequence))
            return cursor.rowcount == 1

    def cancel_outgoing(self, session: str, target: str, kind: int) -> None:
        with self._lock, self.db:
            self.db.execute("DELETE FROM outbox WHERE session=? AND target=? AND kind=?",
                            (session, target, kind))

    def delete_session(self, session: str) -> None:
        """Remove one local game's saved state and related queued data."""
        with self._lock, self.db:
            self.db.execute("DELETE FROM sessions WHERE id=?", (session,))
            for table in ("outbox", "chat", "opaque_states", "cancelled_invites", "pico8_actions", "private_game_data", "move_history", "archived_sessions", "hidden_sessions", "state_history", "wayfarer_visits", "wayfarer_local"):
                self.db.execute(f"DELETE FROM {table} WHERE session=?", (session,))

    def record_pico8_action(self, session: str, revision: int, actor: str, body: bytes) -> None:
        with self._lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO pico8_actions VALUES(?,?,?,?)",
                            (session, revision, actor, body))

    # Retain the old SQL table and method names for persistent PICO-8 installs;
    # the data is generic committed actions keyed by session and revision.
    def record_engine_action(self, session: str, revision: int, actor: str, body: bytes) -> None:
        self.record_pico8_action(session, revision, actor, body)

    def load_pico8_actions(self, session: str, after: int = 0, limit: int = 256) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute("SELECT revision,actor,body FROM pico8_actions "
                                   "WHERE session=? AND revision>? ORDER BY revision LIMIT ?",
                                   (session, after, limit)).fetchall()
        return [{"revision": int(row["revision"]), "actor": row["actor"],
                 "action": bytes(row["body"])} for row in rows]

    def load_engine_actions(self, session: str, after: int = 0, limit: int = 256) -> list[dict[str, Any]]:
        return self.load_pico8_actions(session, after, limit)

    def remember_cancelled_invite(self, session: str, target: str) -> None:
        with self._lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO cancelled_invites VALUES (?,?)", (session, target))

    def was_invite_cancelled(self, session: str, target: str) -> bool:
        with self._lock:
            return self.db.execute("SELECT 1 FROM cancelled_invites WHERE session=? AND target=?",
                                   (session, target)).fetchone() is not None

    def add_chat(self, session: str, sender: str, sequence: int, body: str, delivery: str) -> bool:
        with self._lock, self.db:
            cursor = self.db.execute("INSERT OR IGNORE INTO chat VALUES(?,?,?,?,?,?)",
                                     (session, sender, sequence, body, delivery, time.time()))
            return cursor.rowcount == 1

    def set_chat_delivery(self, session: str, sender: str, sequence: int, delivery: str) -> None:
        with self._lock, self.db:
            self.db.execute("UPDATE chat SET delivery=? WHERE session=? AND sender=? AND sequence=?",
                            (delivery, session, sender, sequence))

    def load_chat(self, session: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM (SELECT * FROM chat WHERE session=? ORDER BY created DESC LIMIT ?) ORDER BY created",
                                   (session, limit)).fetchall()
        return [dict(row) for row in rows]

    def add_opaque_state(self, session: str, sender: str, sequence: int, body: bytes,
                         delivery: str) -> bool:
        with self._lock, self.db:
            cursor = self.db.execute("INSERT OR IGNORE INTO opaque_states VALUES(?,?,?,?,?,?)",
                                     (session, sender, sequence, body, delivery, time.time()))
            return cursor.rowcount == 1

    def set_opaque_delivery(self, session: str, sender: str, sequence: int, delivery: str) -> None:
        with self._lock, self.db:
            self.db.execute("UPDATE opaque_states SET delivery=? WHERE session=? AND sender=? AND sequence=?",
                            (delivery, session, sender, sequence))

    def load_opaque_states(self, session: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM (SELECT * FROM opaque_states WHERE session=? ORDER BY created DESC LIMIT ?) ORDER BY created",
                                   (session, limit)).fetchall()
        return [{**dict(row), "body": bytes(row["body"])} for row in rows]

    def load_pico8_opaque(self, session: str, after_id: int = 0, limit: int = 256) -> list[dict[str, Any]]:
        """Bounded, ordered side-channel stream for the PICO-8 bridge only."""
        with self._lock:
            rows = self.db.execute(
                "SELECT rowid,sender,sequence,body,delivery FROM opaque_states "
                "WHERE session=? AND rowid>? AND CAST(body AS TEXT) LIKE 'P8:%' "
                "ORDER BY rowid LIMIT ?", (session, after_id, limit)).fetchall()
        return [{"id": row["rowid"], "sender": row["sender"],
                 "sequence": row["sequence"],
                 "delivery": row["delivery"],
                 "body": bytes(row["body"]).decode("utf-8")}
                for row in rows if bytes(row["body"]).startswith(b"P8:")]

    def pico8_opaque_delivery(self, session: str, sender: str, sequence: int) -> str | None:
        with self._lock:
            row = self.db.execute("SELECT delivery FROM opaque_states "
                                  "WHERE session=? AND sender=? AND sequence=?",
                                  (session, sender, sequence)).fetchone()
        return row["delivery"] if row else None

    def engine_opaque_delivery(self, session: str, sender: str, sequence: int) -> str | None:
        return self.pico8_opaque_delivery(session, sender, sequence)

    def load_engine_opaque(self, session: str, after_id: int = 0,
                           limit: int = 256) -> list[dict[str, Any]]:
        """The external-game side channel, separated from PICO-8 checkpoint traffic."""
        with self._lock:
            rows = self.db.execute(
                "SELECT rowid,sender,sequence,body,delivery,created FROM opaque_states "
                "WHERE session=? AND rowid>? AND CAST(body AS TEXT) LIKE 'RA:%' "
                "ORDER BY rowid LIMIT ?", (session, after_id, limit)).fetchall()
        return [{"id": row["rowid"], "sender": row["sender"],
                 "sequence": row["sequence"], "delivery": row["delivery"],
                 "created": row["created"],
                 "body": bytes(row["body"]).decode("utf-8")}
                for row in rows if bytes(row["body"]).startswith(b"RA:")]

    def close(self) -> None:
        with self._lock:
            self.db.close()
