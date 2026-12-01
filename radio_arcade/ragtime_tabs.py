"""First-party-feeling native Ragtime UI for Radio Arcade.

Ragtime owns the window, controls, theme and radio. ArcadeService owns every
session and game rule. This module only presents those sessions and proposes
moves; ArcadeService remains the authority that validates and transmits them.
"""

from __future__ import annotations

from math import cos, pi, sin, sqrt

try:
    from ragtime_plugin import ui, linear, radial
except ImportError:  # Running against an older SDK without native tabs.
    ui = None
    linear = radial = None

from .game_guides import guide_for
from .games.hexxagon import pack_move as pack_hex_move
from .games.signal_siege import pack_play, pack_draft

LOBBY = "arcade"
MAX_GAME_TABS = 7  # Ragtime allows eight plugin tabs, including the lobby.
NATIVE_GAMES = frozenset(
    {"tic-tac-toe", "connect-four", "nim", "hexxagon", "signal-siege"}
)
NATIVE_GRIDS = frozenset({"tic-tac-toe", "connect-four"})
LOBBY_FILTERS = (
    ("all", "All"),
    ("invites", "Invitations"),
    ("active", "In progress"),
    ("turn", "My turn"),
    ("history", "History"),
)
LOBBY_VIEWS = (("tables", "Tables"), ("games", "Game library"))
GAME_PANELS = (
    ("overview", "Overview"),
    ("moves", "Moves"),
    ("chat", "Chat"),
    ("guide", "How to play"),
)
GAME_COPY = {
    "tic-tac-toe": "A quick three-in-a-row duel.",
    "connect-four": "Drop discs and connect four.",
    "nim": "Take stones; avoid the last move.",
    "open-word-tiles": "Build words and score premium squares.",
    "battleship-classic": "Deploy a fleet and find the enemy.",
    "scorched-earth": "Artillery, terrain and tactical shots.",
    "hexxagon": "Clone, jump and convert the board.",
    "signal-siege": "Cooperative card combat against interference.",
    "sea-warfare": "A tactical naval battle with special abilities.",
}
# Exact visual family of Radio Arcade's web/Qt clients (web_assets/style.css).
# These are canvas colours only; the surrounding menus, fields and tabs remain
# Ragtime's native, accessible widgets and follow its system theme.
ARCADE = {
    "bg": "#070b12",
    "panel": "#101826",
    "raised": "#131d2e",
    "surface": "#0a111c",
    "surface-hover": "#152336",
    "line": "#29384c",
    "text": "#f1f5f9",
    "muted": "#94a3b8",
    "quiet": "#71819a",
    "mint": "#00f5c4",
    "violet": "#b9a8fc",
    "amber": "#fbbf24",
    "red": "#f87171",
    "blue": "#7dd3fc",
}
GAME_GLYPHS = {
    "tic-tac-toe": "✕○",
    "connect-four": "●四",
    "nim": "◆",
    "open-word-tiles": "▤",
    "battleship-classic": "⚓",
    "sea-warfare": "⚔",
    "scorched-earth": "✷",
    "hexxagon": "⬡",
    "signal-siege": "▤",
}
GAME_ACCENTS = {
    "tic-tac-toe": ARCADE["mint"],
    "connect-four": ARCADE["amber"],
    "nim": "#61dfb8",
    "open-word-tiles": ARCADE["violet"],
    "battleship-classic": ARCADE["blue"],
    "scorched-earth": "#fb923c",
    "hexxagon": ARCADE["violet"],
    "signal-siege": ARCADE["mint"],
    "sea-warfare": ARCADE["blue"],
}


def _arcade_backdrop(canvas):
    """Paint Radio Arcade's midnight arena within Ragtime's native tab frame."""
    w, h = canvas.width, canvas.height
    canvas.pen(None)
    canvas.brush(
        linear(
            0,
            0,
            max(1, w),
            max(1, h),
            ((0.0, "#141f32"), (0.48, "#0b111b"), (1.0, "#06090e")),
        )
    )
    canvas.rect(0, 0, w, h)
    # The glow echoes the original Arcade hero without taking the focus from
    # game state; the whole background is readable in light Ragtime themes.
    canvas.brush(
        radial(w * 0.77, 0, max(170, w * 0.7), ((0.0, "#1c3043"), (1.0, "#0b111b")))
    )
    canvas.rect(0, 0, w, min(h, 90))
    canvas.pen("#263448", 1)
    canvas.line(0, min(h, 79), w, min(h, 79))


def _arcade_panel(canvas, x, y, w, h, *, accent=None, selected=False, radius=12):
    """A slightly raised game card, like the desktop and browser clients."""
    canvas.pen(
        accent if selected and accent else ARCADE["line"], 1.5 if selected else 1
    )
    canvas.brush(
        linear(
            x,
            y,
            x + max(1, w),
            y + max(1, h),
            ((0.0, ARCADE["raised"]), (1.0, ARCADE["surface"])),
        )
    )
    canvas.rect(x, y, w, h, radius=radius)
    if accent:
        canvas.pen(None)
        canvas.brush(accent)
        canvas.rect(x + 1, y + 9, 3, max(4, h - 18), radius=1.5)


def _arcade_brand_mark(canvas, x, y, size=27):
    """Radio Arcade's small diamond / signal-bar identity, no image assets."""
    c = size / 2
    canvas.pen("#8273b9", 1.5)
    canvas.brush("#1f203b")
    canvas.polygon(((x + c, y), (x + size, y + c), (x + c, y + size), (x, y + c)))
    canvas.pen(None)
    for dx, height, colour in (
        (-6, 9, ARCADE["violet"]),
        (0, 15, ARCADE["mint"]),
        (6, 6, ARCADE["violet"]),
    ):
        canvas.brush(colour)
        canvas.rect(x + c + dx - 1.2, y + c - height / 2, 2.4, height, radius=1)


def _arcade_eyebrow(canvas, x, y, words, colour=None):
    canvas.text_colour(colour or ARCADE["muted"])
    canvas.font(10, bold=True, family="sans")
    canvas.text(x, y, words)


def _arcade_status_colour(row, call):
    status = row.get("status")
    if status == "active":
        return ARCADE["mint"] if row.get("current_player") == call else ARCADE["violet"]
    if status in ("invited", "joining"):
        return ARCADE["amber"]
    if status == "finished":
        return ARCADE["blue"]
    return ARCADE["muted"]


def grid_geometry(width, height, columns, rows):
    """Return a centered, bounded board rectangle in canvas coordinates."""
    if width <= 0 or height <= 0 or columns <= 0 or rows <= 0:
        return None
    area_w = max(0.0, width - 36.0)
    area_h = max(0.0, height - 170.0)
    cell = min(area_w / columns, area_h / rows, 76.0)
    if cell < 12:
        return None
    return ((width - columns * cell) / 2, 128.0, cell, columns, rows)


def grid_action(game, view, geometry, x, y):
    """A click only proposes a legal-sized move; ArcadeService validates it."""
    if game not in NATIVE_GRIDS or not isinstance(view, dict) or geometry is None:
        return None
    ox, oy, step, columns, rows = geometry
    if not (ox <= x < ox + columns * step and oy <= y < oy + rows * step):
        return None
    col, row = int((x - ox) // step), int((y - oy) // step)
    cells = view.get("cells", ())
    if len(cells) != columns * rows:
        return None
    if game == "tic-tac-toe":
        index = row * columns + col
        return bytes((index,)) if cells[index] == " " else None
    if game == "connect-four":
        return bytes((col,)) if cells[col] == " " else None
    return None


def hex_geometry(width, height, cells):
    """Map axial Hexxagon coordinates to a centered set of hex hit targets."""
    if width <= 0 or height <= 0 or not cells:
        return {}, 0.0
    points = {
        int(cell["id"]): (sqrt(3) * (cell["q"] + cell["r"] / 2), 1.5 * cell["r"])
        for cell in cells
    }
    min_x = min(x for x, _ in points.values())
    max_x = max(x for x, _ in points.values())
    min_y = min(y for _, y in points.values())
    max_y = max(y for _, y in points.values())
    radius = min(
        (width - 64) / (max_x - min_x + 2), (height - 178) / (max_y - min_y + 2), 27.0
    )
    if radius < 5:
        return {}, 0.0
    mid_x, mid_y = width / 2, 145 + max(0, height - 310) / 2
    centres = {
        cell_id: (
            mid_x + (x - (min_x + max_x) / 2) * radius,
            mid_y + (y - (min_y + max_y) / 2) * radius,
        )
        for cell_id, (x, y) in points.items()
    }
    return centres, radius


def hex_cell_at(centres, radius, x, y):
    """Return the closest hex within its clickable radius, if any."""
    if not centres or radius <= 0:
        return None
    cell_id, distance = min(
        ((key, (cx - x) ** 2 + (cy - y) ** 2) for key, (cx, cy) in centres.items()),
        key=lambda item: item[1],
    )
    return cell_id if distance <= (radius * 0.92) ** 2 else None


def _clamp(value, low, high):
    return max(low, min(high, value))


class NativeArcadeTabs:
    """A dashboard and up to seven independently closeable game tabs."""

    def __init__(self, plugin, bridge):
        self.plugin, self.bridge = plugin, bridge
        self.enabled = ui is not None and all(
            hasattr(plugin, method)
            for method in (
                "on_paint",
                "on_pointer",
                "on_control",
                "on_tab_closed",
                "open_tab",
            )
        )
        self.opened = set()
        self.sent = {}
        self.selected = None
        self.selected_game = "tic-tac-toe"
        self.filter = "all"
        self.lobby_view = "tables"
        self.panels = {}
        # Unread chat is keyed by session, so it survives closing/reopening a
        # native tab. Opening the Chat panel clears that session's count.
        self.unread_chat = {}
        self.drafts = {}
        self.hitboxes = {}
        self.home_hitboxes = {}
        self.home_session_hitboxes = []
        self.nim_pile = {}
        self.nim_amount = {}
        self.hex_source = {}
        self.siege_card = {}
        self.siege_target = {}
        self.siege_reward = {}
        self._last_error = ""
        if self.enabled:
            plugin.on_paint(self.paint)
            plugin.on_pointer(self.pointer)
            plugin.on_control(self.control)
            plugin.on_tab_closed(self.closed)

    def available(self):
        return bool(
            self.enabled
            and getattr(self.plugin, "ready", False)
            and getattr(self.plugin, "has_tabs", False)
        )

    def ready(self):
        if self.available():
            self.show_lobby(focus=False)

    def station_changed(self):
        for tab in list(self.opened):
            if tab != LOBBY:
                self.plugin.close_tab(tab)
                self._forget(tab, clear_unread=True)
        self.unread_chat.clear()
        self.selected = None
        self.selected_game = "tic-tac-toe"
        self.changed()

    def _engine(self):
        return self.bridge.engine

    def _catalog(self):
        if not self._engine():
            return []
        return [
            info
            for info in self._engine().catalog()
            if info.max_players >= 2 and info.clients
        ]

    def _game_info(self, key):
        return next((info for info in self._catalog() if info.key == key), None)

    def _sessions(self):
        return self._engine().sessions() if self._engine() else []

    def _session(self, sid):
        try:
            return self._engine().session(sid) if self._engine() else None
        except (KeyError, ValueError):
            return None

    def _visible_sessions(self):
        rows = self._sessions()
        if self.filter == "invites":
            rows = [
                r
                for r in rows
                if not r.get("archived") and r["status"] in ("invited", "joining")
            ]
        elif self.filter == "active":
            rows = [
                r
                for r in rows
                if not r.get("archived")
                and r["status"] in ("active", "lobby", "joining", "observing")
            ]
        elif self.filter == "turn":
            rows = [
                r
                for r in rows
                if not r.get("archived")
                and r["status"] == "active"
                and r.get("current_player") == self.plugin.call
            ]
        elif self.filter == "history":
            rows = [
                r
                for r in rows
                if r.get("archived") or r["status"] in ("finished", "cancelled")
            ]
        else:
            rows = [r for r in rows if not r.get("archived")]
        return rows

    def _layout(self, tab, layout, focus=None):
        if not self.available():
            return
        if tab not in self.opened:
            self.opened.add(tab)
            self.sent[tab] = dict(layout)
            self.plugin.open_tab(tab, focus=focus, **layout)
            return
        old = self.sent.setdefault(tab, {})
        changed = {k: value for k, value in layout.items() if old.get(k) != value}
        if changed or focus:
            old.update(changed)
            self.plugin.update_tab(tab, focus=focus, **changed)

    def _forget(self, tab, *, clear_unread=False):
        self.opened.discard(tab)
        if clear_unread and tab.startswith("game:"):
            self.unread_chat.pop(tab[5:], None)
        self.sent.pop(tab, None)
        self.drafts.pop(tab, None)
        self.hitboxes.pop(tab, None)
        self.home_hitboxes.pop(tab, None)
        if tab == LOBBY:
            self.home_session_hitboxes = []
        self.panels.pop(tab, None)
        self.nim_pile.pop(tab, None)
        self.nim_amount.pop(tab, None)
        self.hex_source.pop(tab, None)
        self.siege_card.pop(tab, None)
        self.siege_target.pop(tab, None)
        self.siege_reward.pop(tab, None)

    def show_lobby(self, focus=True):
        if not self.available():
            return False
        self._layout(LOBBY, self._lobby_layout(), focus=focus)
        self.plugin.refresh(LOBBY)
        return True

    def show_game(self, sid, focus=True):
        if not self.available():
            return False
        row = self._session(sid)
        if row is None:
            return self.show_lobby(focus)
        tab = "game:" + str(sid)
        if tab not in self.opened and len(self.opened) >= MAX_GAME_TABS + 1:
            self._error(
                "Ragtime allows at most eight Radio Arcade tabs. Close a table first."
            )
            return self.show_lobby(focus)
        self._layout(tab, self._game_layout(row, tab), focus=focus)
        self.plugin.refresh(tab)
        return True

    def changed(self, sid=None, name=None, data=None):
        """Called on the plugin thread, never on ArcadeService's worker thread."""
        if not self.available():
            return
        if LOBBY in self.opened:
            self._layout(LOBBY, self._lobby_layout())
            self.plugin.refresh(LOBBY)
        if name == "chat_message" and sid:
            message = (data or {}).get("message", {})
            sender = message.get("sender") if isinstance(message, dict) else None
            tab = "game:" + str(sid)
            if (
                sender
                and sender != self.plugin.call
                and self.panels.get(tab, "overview") != "chat"
            ):
                self.unread_chat[str(sid)] = min(
                    99, self.unread_chat.get(str(sid), 0) + 1
                )
        for tab in tuple(self.opened):
            if not tab.startswith("game:"):
                continue
            row = self._session(tab[5:])
            if row is None:
                self.plugin.close_tab(tab)
                self._forget(tab, clear_unread=True)
            else:
                self._layout(tab, self._game_layout(row, tab))
                self.plugin.refresh(tab)

    def _status(self, row):
        status = row.get("status", "unknown")
        if status == "active":
            next_call = row.get("current_player")
            if next_call:
                return (
                    "Your move"
                    if next_call == self.plugin.call
                    else "Waiting for " + next_call
                )
        if status == "invited":
            return "Invitation received"
        if status == "joining":
            return "Joining · awaiting confirmation"
        if status == "finished":
            view = row.get("view") or {}
            if view.get("winner"):
                return str(view["winner"]) + " won"
            return "Game finished"
        if status == "cancelled":
            return "Invitation cancelled"
        if status == "observing":
            return "Observing"
        return status.replace("_", " ").title()

    def _other_stations(self, row):
        return [
            call
            for call in row.get("players", []) + row.get("invited", [])
            if call and call not in (self.plugin.call, "*")
        ]

    def _short_status(self, row):
        status = row.get("status", "")
        if status == "active":
            return (
                "YOUR TURN"
                if row.get("current_player") == self.plugin.call
                else "IN PLAY"
            )
        return {
            "invited": "INVITED",
            "joining": "JOINING",
            "lobby": "LOBBY",
            "finished": "FINISHED",
            "cancelled": "CANCELLED",
            "observing": "OBSERVING",
        }.get(status, status.upper()[:16])

    def _lobby_layout(self):
        sessions = self._visible_sessions()
        ids = {row["id"] for row in sessions}
        if self.selected not in ids:
            self.selected = None
        catalog = self._catalog()
        if self.selected_game not in {g.key for g in catalog} and catalog:
            self.selected_game = catalog[0].key
        selected = next((s for s in sessions if s["id"] == self.selected), None)
        selected_game = self._game_info(self.selected_game)
        active_count = sum(
            r["status"] == "active" and not r.get("archived") for r in self._sessions()
        )
        invite_count = sum(
            r["status"] in ("invited", "joining") and not r.get("archived")
            for r in self._sessions()
        )
        turn_count = sum(
            r["status"] == "active"
            and r.get("current_player") == self.plugin.call
            and not r.get("archived")
            for r in self._sessions()
        )
        history_count = sum(
            r.get("archived") or r["status"] in ("finished", "cancelled")
            for r in self._sessions()
        )

        toolbar = [
            ui.choice(
                "filter",
                [ui.option(value, label) for value, label in LOBBY_FILTERS],
                value=self.filter,
                tip="Filter your local game tables",
            ),
            ui.button("new", "New game…"),
            ui.button("refresh", "Refresh"),
            ui.stretch(),
            ui.button("full", "Open full app"),
        ]
        side = [
            ui.choice(
                "lobby-view",
                [ui.option(value, label) for value, label in LOBBY_VIEWS],
                value=self.lobby_view,
            )
        ]
        if self.lobby_view == "games":
            game_rows = [
                ui.cells(
                    g.key,
                    g.name,
                    "%d–%d" % (g.min_players, g.max_players),
                    "Native" if g.key in NATIVE_GAMES else "Full UI",
                )
                for g in catalog
            ]
            side += [
                ui.label("GAME LIBRARY"),
                ui.table(
                    "games",
                    ["Game", "Players", "Interface"],
                    game_rows,
                    value=self.selected_game,
                ),
                ui.label(
                    GAME_COPY.get(
                        self.selected_game, "Play over Ragtime with another station."
                    )
                ),
                ui.button(
                    "invite-game", "Invite station", enabled=selected_game is not None
                ),
            ]
        else:
            session_rows = []
            for row in sessions[:500]:
                peers = ", ".join(self._other_stations(row)) or "Solo / open"
                session_rows.append(
                    ui.cells(
                        row["id"],
                        row.get("game", "Game"),
                        peers,
                        self._short_status(row),
                    )
                )
            side += [
                ui.label("YOUR TABLES"),
                ui.table(
                    "sessions",
                    ["Game", "Station", "Status"],
                    session_rows,
                    value=self.selected,
                ),
                ui.label(
                    self._session_summary(selected)
                    if selected
                    else (
                        "No tables match this filter."
                        if not sessions
                        else "Select a table to see its details, or double-click to open."
                    )
                ),
                ui.button("open", "Open table", enabled=selected is not None),
                ui.button(
                    "accept",
                    "Accept invitation",
                    enabled=bool(
                        selected
                        and selected["status"] == "invited"
                        and selected.get("coordinator") != self.plugin.call
                    ),
                ),
                ui.button(
                    "archive",
                    "Archive locally",
                    enabled=bool(
                        selected
                        and selected["status"] in ("finished", "cancelled")
                        and not selected.get("archived")
                    ),
                ),
                ui.button(
                    "restore",
                    "Restore to tables",
                    enabled=bool(selected and selected.get("archived")),
                ),
            ]
        return {
            "title": "Radio Arcade",
            "toolbar": toolbar,
            "side": side,
            "status": (
                "%s  ·  %d active  ·  %d invitations  ·  %d your turn  ·  %d history"
                % (
                    self.plugin.call or "No callsign",
                    active_count,
                    invite_count,
                    turn_count,
                    history_count,
                )
            ),
            "canvas": ui.canvas(background=ARCADE["bg"]),
        }

    def _session_summary(self, row):
        if not row:
            return ""
        peers = ", ".join(self._other_stations(row)) or "No other stations yet"
        return "%s\n%s\n%s\nRevision %s" % (
            row.get("game", "Game"),
            peers,
            self._status(row),
            row.get("revision", 0),
        )

    def _create(self, game_key=None):
        if not self._engine():
            return
        catalog = self._catalog()
        if not catalog:
            return self._error("No games are currently available")
        options = [ui.option(g.key, g.name) for g in catalog]
        key = game_key if game_key in {g.key for g in catalog} else self.selected_game
        info = self._game_info(key)
        fields = [
            ui.text_field(
                "peer", "Station callsign (leave blank for a solo game)", max=10
            )
        ]
        if game_key is None:
            fields.insert(0, ui.choice_field("game", options, value=key, label="Game"))
        text = (
            "Invite another station to %s. The invitation is sent through Ragtime."
            % info.name
            if info
            else "Choose a game and invite another station."
        )
        if info and info.min_players == 1:
            text += " This game can also be started locally without an opponent."
        self.plugin.ask(
            "Start a game",
            fields=fields,
            text=text,
            ok="Start / invite",
            tab=LOBBY,
            on_answer=lambda values: self._created(values, key if game_key else None),
        )

    def _created(self, values, preset_game=None):
        if values is None:
            return
        try:
            game = preset_game or values.get("game", "tic-tac-toe")
            info = self._game_info(game)
            if info is None:
                raise ValueError("That game is no longer available")
            peer = str(values.get("peer", "")).strip().upper()
            if peer:
                sid = self._engine().create_game(game, peer=peer)
            elif info.min_players == 1:
                sid = self._engine().create_game(game)
                self._engine().start_game(sid)
            else:
                raise ValueError("Enter another station's callsign for this game")
            self.selected = sid
            self.show_game(sid)
            self.changed(sid)
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            self._error(exc)

    def _invite_more(self, sid):
        row = self._session(sid)
        if (
            not row
            or row["status"] != "lobby"
            or row.get("coordinator") != self.plugin.call
        ):
            return
        info = self._engine().registry.by_id(row["game_id"])
        remaining = (
            info.max_players - len(row.get("players", [])) - len(row.get("invited", []))
        )
        if remaining <= 0:
            return self._error("This table is full")
        self.plugin.ask(
            "Invite another station",
            fields=[ui.text_field("peer", "Station callsign", max=10)],
            text="%d seat%s remaining in %s."
            % (remaining, "" if remaining == 1 else "s", info.name),
            ok="Send invitation",
            tab="game:" + sid,
            on_answer=lambda values: self._invite_more_answer(sid, values),
        )

    def _invite_more_answer(self, sid, values):
        if values is None:
            return
        try:
            peer = str(values.get("peer", "")).strip().upper()
            if not peer:
                raise ValueError("Enter another station's callsign")
            self._perform(self._engine().invite_player, sid, peer)
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            self._error(exc)

    def _forfeit(self, sid):
        self.plugin.ask(
            "Forfeit this game?",
            fields=[ui.check_field("confirm", "I understand this ends the game")],
            text="This sends a resignation to the other station and records the result.",
            ok="Forfeit",
            cancel="Keep playing",
            tab="game:" + sid,
            on_answer=lambda values: self._forfeit_answer(sid, values),
        )

    def _forfeit_answer(self, sid, values):
        if not values or not values.get("confirm"):
            return
        self._perform(self._engine().forfeit_game, sid)

    def _archive(self, sid, archived=True):
        try:
            self._engine().archive_game(sid, archived)
            tab = "game:" + sid
            if archived:
                self.unread_chat.pop(sid, None)
            if archived and tab in self.opened:
                self.plugin.close_tab(tab)
                self._forget(tab, clear_unread=True)
                self.show_lobby()
            else:
                if not archived:
                    self.filter = "all"
                    self.lobby_view = "tables"
                    self.selected = sid
                self.changed(sid)
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            self._error(exc)

    def _send_chat(self, tab, sid):
        body = self.drafts.get(tab, "").strip()
        if not body:
            return
        if len(body.encode("utf-8")) > 160:
            return self._error("Table messages may not exceed 160 bytes")
        if self._perform(self._engine().send_chat, sid, body):
            self.drafts[tab] = ""
            self.changed(sid)

    def _game_layout(self, row, tab):
        sid = row["id"]
        state = row["status"]
        me = self.plugin.call
        info = self._engine().registry.by_id(row["game_id"])
        can_accept = state == "invited" and row.get("coordinator") != me
        can_start = (
            state == "lobby"
            and row.get("coordinator") == me
            and (
                len(row.get("players", [])) >= info.min_players
                and not row.get("invited")
            )
        )
        can_invite = (
            state == "lobby"
            and row.get("coordinator") == me
            and not row.get("hosted")
            and len(row.get("players", [])) + len(row.get("invited", []))
            < info.max_players
        )
        can_play = (
            state == "active"
            and row.get("current_player") == me
            and not row.get("pending_action")
        )
        can_forfeit = state == "active" and me in row.get("players", [])
        can_archive = state in ("finished", "cancelled") and not row.get("archived")
        can_restore = bool(row.get("archived"))
        panel = self.panels.setdefault(tab, "overview")
        try:
            history = self._engine().chat_history(sid)[-30:]
        except (KeyError, ValueError):
            history = []
        try:
            moves = self._engine().move_history(sid)[-60:]
        except (KeyError, ValueError):
            moves = []
        panel_options = []
        unread = self.unread_chat.get(sid, 0)
        for value, label in GAME_PANELS:
            if value == "chat" and unread:
                label = "%s (%d)" % (label, unread)
            panel_options.append(ui.option(value, label))
        side = [ui.choice("panel", panel_options, value=panel)]
        if panel == "moves":
            side += [
                ui.label("MOVE HISTORY"),
                ui.table(
                    "move-history",
                    ["Rev", "Station", "Move"],
                    [
                        ui.cells(
                            str(m["revision"]), m["actor"], str(m["description"])[:110]
                        )
                        for m in moves
                    ],
                ),
            ]
        elif panel == "chat":
            side += [
                ui.label("TABLE CHAT"),
                ui.rows(
                    "chat-history",
                    [
                        ui.row(
                            str(i),
                            ("%s  %s" % (m.get("sender", "?"), m.get("body", "")))[
                                :170
                            ],
                        )
                        for i, m in enumerate(history)
                    ],
                    follow=True,
                )
                if history
                else ui.label("No messages yet."),
            ]
        elif panel == "guide":
            side += [
                ui.label("HOW TO PLAY"),
                ui.rows(
                    "game-guide",
                    [
                        ui.row(str(i), line)
                        for i, line in enumerate(guide_for(info.key))
                    ],
                ),
            ]
        else:
            player_rows = []
            scores = (row.get("view") or {}).get("scores", {})
            for index, call in enumerate(row.get("players", [])):
                role = (
                    "You"
                    if call == me
                    else "Opponent"
                    if len(row.get("players", [])) == 2
                    else "Station %d" % (index + 1)
                )
                turn = (
                    "Your turn"
                    if row.get("current_player") == call
                    else "Playing"
                    if state == "active"
                    else "Ready"
                )
                score = scores.get(call, "") if isinstance(scores, dict) else ""
                player_rows.append(ui.cells(call, call, role, turn, score))
            side += [
                ui.label("PLAYERS"),
                ui.table(
                    "players", ["Station", "Seat", "Status", "Score"], player_rows
                ),
                ui.label("LAST MOVE"),
                ui.label(
                    (
                        "%s · %s"
                        % (
                            row["last_move"].get("actor", ""),
                            row["last_move"].get("description", ""),
                        )
                    )
                    if row.get("last_move")
                    else "No moves yet."
                ),
                ui.label("SESSION"),
                ui.label("%s  ·  Revision %s" % (sid, row.get("revision", 0))),
            ]
            if row.get("invited"):
                side.append(ui.label("Invited: " + ", ".join(row["invited"])))
            if row.get("error"):
                side.append(ui.label("Radio: " + str(row["error"])[:120]))

        toolbar = [
            ui.button("lobby", "All games"),
            ui.button("accept", "Accept invitation", enabled=can_accept),
            ui.button("start", "Start game", enabled=can_start),
            ui.button("invite", "Invite station", enabled=can_invite),
            ui.button(
                "sync", "Sync", enabled=state in ("active", "finished", "joining")
            ),
            ui.button("resend", "Resend", enabled=bool(row.get("pending_action"))),
            ui.menu(
                "more",
                "More",
                [
                    ui.item("guide", "How to play"),
                    ui.separator(),
                    ui.item("forfeit", "Forfeit game", enabled=can_forfeit),
                    ui.item("archive", "Archive locally", enabled=can_archive),
                    ui.item("restore", "Restore to tables", enabled=can_restore),
                ],
            ),
            ui.stretch(),
        ]
        if info.key not in NATIVE_GAMES:
            toolbar.append(ui.button("full", "Open full game"))
        bottom = [
            ui.entry(
                "chat-input",
                value=self.drafts.get(tab, ""),
                placeholder="Message to the table",
                max=160,
                live=True,
                enabled=state in ("active", "finished", "lobby"),
            ),
            ui.button(
                "send-chat", "Send", enabled=bool(self.drafts.get(tab, "").strip())
            ),
        ]
        view = row.get("view") or {}
        if info.key == "nim" and state == "active":
            piles = view.get("piles", [])
            selected = self.nim_pile.get(tab)
            count = (
                piles[selected]
                if isinstance(selected, int) and 0 <= selected < len(piles)
                else 0
            )
            if selected is None or not count:
                bottom.append(ui.label("Select a pile on the board to choose stones."))
                bottom.append(ui.button("nim-take", "Take stones", enabled=False))
            elif count == 1:
                bottom.append(
                    ui.label("One stone remains in pile %d." % (selected + 1))
                )
                bottom.append(
                    ui.button("nim-take", "Take 1 stone", enabled=bool(can_play))
                )
            else:
                amount = _clamp(self.nim_amount.get(tab, 1), 1, count)
                bottom += [
                    ui.slider(
                        "nim-amount",
                        1,
                        count,
                        value=amount,
                        label="Take from pile %d" % (selected + 1),
                        enabled=bool(can_play),
                    ),
                    ui.button("nim-take", "Take stones", enabled=bool(can_play)),
                ]
        if info.key == "signal-siege" and state == "active":
            if view.get("phase") == "draft":
                rewards = view.get("rewards", [])
                bottom += [
                    ui.choice(
                        "siege-reward",
                        [ui.option(r["slot"], r["name"]) for r in rewards],
                        value=self.siege_reward.get(tab, 0),
                        enabled=can_play,
                    ),
                    ui.button(
                        "siege-draft", "Choose card", enabled=bool(can_play and rewards)
                    ),
                ]
            else:
                current_station = next(
                    (s for s in view.get("stations", []) if s.get("callsign") == me), {}
                )
                hand = current_station.get("hand", [])
                bottom += [
                    ui.choice(
                        "siege-card",
                        [ui.option(c["slot"], c["name"]) for c in hand],
                        value=self.siege_card.get(tab, 0),
                        enabled=can_play,
                    ),
                    ui.choice(
                        "siege-target",
                        [
                            ui.option(i, s["callsign"])
                            for i, s in enumerate(view.get("stations", []))
                        ],
                        value=self.siege_target.get(tab, 0),
                        enabled=can_play,
                    ),
                    ui.button(
                        "siege-play", "Play card", enabled=bool(can_play and hand)
                    ),
                ]
        status = "%s  ·  %s  ·  Rev %s%s" % (
            sid,
            self._status(row),
            row.get("revision", 0),
            "  ·  Move pending" if row.get("pending_action") else "",
        )
        if row.get("archived"):
            status += "  ·  Archived locally"
        return {
            "title": info.name[:68],
            "toolbar": toolbar,
            "side": side,
            "bottom": bottom,
            "status": status,
            "canvas": ui.canvas(background=ARCADE["bg"]),
        }

    def _error(self, message):
        self._last_error = str(message)
        self.plugin.log("Radio Arcade native tab:", self._last_error)
        if self.available():
            self.plugin.tell(self._last_error, title="Radio Arcade")

    def _perform(self, action, *args):
        if not self._engine():
            return self._error("No Radio Arcade station is ready")
        try:
            action(*args)
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            self._error(exc)
            return False
        self.changed()
        return True

    def control(self, tab, control, value, what):
        if tab not in self.opened:
            return
        if control == "full":
            self.bridge.raise_full_window()
            return
        if tab == LOBBY:
            if control == "new":
                self._create()
            elif control == "refresh":
                self.changed()
            elif control == "filter" and value in {v for v, _ in LOBBY_FILTERS}:
                self.filter, self.selected = value, None
                self._layout(LOBBY, self._lobby_layout())
                self.plugin.refresh(LOBBY)
            elif control == "lobby-view" and value in {v for v, _ in LOBBY_VIEWS}:
                self.lobby_view = value
                self._layout(LOBBY, self._lobby_layout())
                self.plugin.refresh(LOBBY)
            elif control == "games":
                self.selected_game = str(value or self.selected_game)
                if what == "open":
                    self._create(self.selected_game)
                else:
                    self._layout(LOBBY, self._lobby_layout())
            elif control == "sessions":
                self.selected = str(value) if value else None
                if what == "open" and self.selected:
                    self.show_game(self.selected)
                else:
                    self._layout(LOBBY, self._lobby_layout())
                    self.plugin.refresh(LOBBY)
            elif control == "open" and self.selected:
                self.show_game(self.selected)
            elif control == "accept" and self.selected:
                self._perform(self._engine().accept_invite, self.selected)
                self.show_game(self.selected)
            elif control == "invite-game":
                self._create(self.selected_game)
            elif control == "archive" and self.selected:
                self._archive(self.selected, True)
            elif control == "restore" and self.selected:
                self._archive(self.selected, False)
            return
        if not tab.startswith("game:"):
            return
        sid = tab[5:]
        row = self._session(sid)
        if row is None:
            return
        if control == "lobby":
            self.show_lobby()
        elif control == "panel" and value in {v for v, _ in GAME_PANELS}:
            self.panels[tab] = value
            if value == "chat":
                self.unread_chat[sid] = 0
            self._layout(tab, self._game_layout(row, tab))
            self.plugin.refresh(tab)
        elif control == "more":
            if value == "guide":
                self.panels[tab] = "guide"
                self._layout(tab, self._game_layout(row, tab))
            elif value == "forfeit" and row["status"] == "active":
                self._forfeit(sid)
            elif value == "archive" and row["status"] in ("finished", "cancelled"):
                self._archive(sid, True)
            elif value == "restore" and row.get("archived"):
                self._archive(sid, False)
        elif control == "accept":
            if (
                row["status"] == "invited"
                and row.get("coordinator") != self.plugin.call
            ):
                self._perform(self._engine().accept_invite, sid)
        elif control == "start":
            if row["status"] == "lobby" and row.get("coordinator") == self.plugin.call:
                self._perform(self._engine().start_game, sid)
        elif control == "invite":
            self._invite_more(sid)
        elif control == "sync":
            if row["status"] in ("active", "finished", "joining"):
                self._perform(self._engine().request_sync, sid)
        elif control == "resend":
            if row.get("pending_action"):
                self._perform(self._engine().resend_pending_action, sid)
        elif control == "nim-amount":
            piles = (row.get("view") or {}).get("piles", [])
            pile = self.nim_pile.get(tab)
            count = (
                piles[pile] if isinstance(pile, int) and 0 <= pile < len(piles) else 0
            )
            self.nim_amount[tab] = _clamp(int(value or 1), 1, max(1, count))
        elif control == "nim-take":
            piles = (row.get("view") or {}).get("piles", [])
            pile = self.nim_pile.get(tab)
            if isinstance(pile, int) and 0 <= pile < len(piles) and piles[pile] > 0:
                amount = _clamp(self.nim_amount.get(tab, 1), 1, piles[pile])
                self.nim_pile.pop(tab, None)
                self.nim_amount.pop(tab, None)
                self._perform(self._engine().legal_action, sid, bytes((pile, amount)))
        elif control == "siege-card":
            self.siege_card[tab] = int(value or 0)
        elif control == "siege-target":
            self.siege_target[tab] = int(value or 0)
        elif control == "siege-play":
            view = row.get("view") or {}
            current = next(
                (
                    s
                    for s in view.get("stations", [])
                    if s.get("callsign") == self.plugin.call
                ),
                {},
            )
            slots = {c["slot"] for c in current.get("hand", [])}
            slot = self.siege_card.get(tab, 0)
            target = self.siege_target.get(tab, 0)
            if slot in slots and 0 <= target < len(view.get("stations", [])):
                self._perform(self._engine().legal_action, sid, pack_play(slot, target))
        elif control == "siege-reward":
            self.siege_reward[tab] = int(value or 0)
        elif control == "siege-draft":
            view = row.get("view") or {}
            rewards = {r["slot"] for r in view.get("rewards", [])}
            choice = self.siege_reward.get(tab, 0)
            if choice in rewards:
                self._perform(self._engine().legal_action, sid, pack_draft(choice))
        elif control == "chat-input":
            self.drafts[tab] = str(value or "")[:160]
            if what == "done":
                self._send_chat(tab, sid)
            elif what == "change":
                self._layout(tab, self._game_layout(row, tab))
        elif control == "send-chat":
            self._send_chat(tab, sid)

    def paint(self, canvas):
        tab = canvas.tab
        if tab not in self.opened:
            return
        _arcade_backdrop(canvas)
        if tab == LOBBY:
            self._paint_lobby(canvas)
            return
        if not tab.startswith("game:"):
            return
        sid = tab[5:]
        row = self._session(sid)
        if not row:
            return
        self._paint_game(canvas, row, tab)

    def _paint_lobby(self, canvas):
        """The recognizable Radio Arcade launcher in Ragtime's canvas."""
        w, h = canvas.width, canvas.height
        sessions = self._sessions()
        active = [
            r for r in sessions if r["status"] == "active" and not r.get("archived")
        ]
        invites = [
            r
            for r in sessions
            if r["status"] in ("invited", "joining") and not r.get("archived")
        ]
        turns = [r for r in active if r.get("current_player") == self.plugin.call]
        history = [
            r
            for r in sessions
            if r.get("archived") or r["status"] in ("finished", "cancelled")
        ]
        _arcade_brand_mark(canvas, 24, 20, 28)
        canvas.text_colour(ARCADE["text"])
        canvas.font(20, bold=True)
        canvas.text(65, 18, "RADIO ARCADE")
        _arcade_eyebrow(canvas, 65, 47, "PLAY TOGETHER · OVER THE AIR")
        if w >= 490:
            canvas.brush(ARCADE["mint"])
            canvas.pen(None)
            canvas.circle(w - 144, 33, 4)
            _arcade_eyebrow(
                canvas, w - 131, 26, self.plugin.call or "NO STATION", ARCADE["mint"]
            )

        stats = (
            ("IN PLAY", len(active), ARCADE["mint"]),
            ("INVITATIONS", len(invites), ARCADE["amber"]),
            ("YOUR TURN", len(turns), ARCADE["violet"]),
            ("HISTORY", len(history), ARCADE["blue"]),
        )
        cols = 4 if w >= 535 else 2
        gap, margin = 10, 24
        stat_w = max(70, (w - 2 * margin - gap * (cols - 1)) / cols)
        for i, (label, count, accent) in enumerate(stats):
            col, row = i % cols, i // cols
            x, y = margin + col * (stat_w + gap), 94 + row * 76
            _arcade_panel(canvas, x, y, stat_w, 66, accent=accent)
            _arcade_eyebrow(canvas, x + 14, y + 12, label, ARCADE["muted"])
            canvas.text_colour(ARCADE["text"])
            canvas.font(24, bold=True)
            canvas.text(x + 14, y + 31, str(count))
        section_y = 94 + ((len(stats) + cols - 1) // cols) * 76 + 10
        canvas.text_colour(ARCADE["text"])
        canvas.font(16, bold=True)
        canvas.text(24, section_y, "CHOOSE YOUR GAME")
        _arcade_eyebrow(
            canvas, 24, section_y + 24, "INVITE A STATION · OPEN A GAME TABLE"
        )

        catalog = self._catalog()
        game_cols = 3 if w >= 690 else 2 if w >= 430 else 1
        left, gap_x, gap_y, card_h = 24, 12, 12, 98
        card_w = max(100, (w - 2 * left - gap_x * (game_cols - 1)) / game_cols)
        top = section_y + 51
        # Leave some space for a context card if there is enough real estate.
        max_rows = max(0, int((h - top - 16 + gap_y) // (card_h + gap_y)))
        visible = catalog[: min(6, game_cols * max_rows)]
        self.home_hitboxes[LOBBY] = []
        self.home_session_hitboxes = []
        for i, info in enumerate(visible):
            col, row = i % game_cols, i // game_cols
            x, y = left + col * (card_w + gap_x), top + row * (card_h + gap_y)
            accent = GAME_ACCENTS.get(info.key, ARCADE["mint"])
            selected = info.key == self.selected_game and self.lobby_view == "games"
            _arcade_panel(
                canvas, x, y, card_w, card_h, accent=accent, selected=selected
            )
            canvas.brush("#192638")
            canvas.pen("#334c5e", 1)
            canvas.rect(x + 13, y + 12, 38, 38, radius=10)
            canvas.text_colour(accent)
            canvas.font(20, bold=True)
            canvas.text(x + 32, y + 19, GAME_GLYPHS.get(info.key, "◈"), anchor="n")
            available = max(6, int((card_w - 72) / 7.3))
            canvas.text_colour(ARCADE["text"])
            canvas.font(13, bold=True)
            canvas.text(x + 60, y + 12, info.name[:available])
            _arcade_eyebrow(
                canvas,
                x + 60,
                y + 33,
                ("PLAY IN RAGTIME" if info.key in NATIVE_GAMES else "FULL GAME UI"),
                accent,
            )
            canvas.text_colour(ARCADE["muted"])
            canvas.font(11)
            canvas.text(
                x + 14,
                y + 58,
                GAME_COPY.get(info.key, "Play over radio.")[
                    : max(9, int((card_w - 22) / 6.5))
                ],
            )
            _arcade_eyebrow(
                canvas,
                x + 14,
                y + 80,
                "%d–%d STATIONS  ·  CLICK TO INVITE"
                % (info.min_players, info.max_players),
            )
            self.home_hitboxes[LOBBY].append((x, y, card_w, card_h, info.key))

        used_rows = (len(visible) + game_cols - 1) // game_cols
        note_y = top + used_rows * (card_h + gap_y) + 2
        if len(catalog) > len(visible) and note_y + 13 < h:
            _arcade_eyebrow(
                canvas,
                24,
                note_y,
                "%d MORE GAMES IN THE LIBRARY →" % (len(catalog) - len(visible)),
                ARCADE["violet"],
            )
        if not catalog and top + 28 < h:
            _arcade_eyebrow(canvas, 24, top, "NO GAMES AVAILABLE IN THIS INSTALLATION")

        # The game list remains a native Ragtime table; this preview is a
        # shortcut to the most actionable game, not a competing session store.
        next_table = next(
            (
                r
                for r in sessions
                if not r.get("archived")
                and (r["status"] == "invited" or r in turns or r in active)
            ),
            None,
        )
        preview_y = note_y + (24 if len(catalog) > len(visible) else 4)
        if next_table and h - preview_y >= 91:
            _arcade_panel(
                canvas,
                24,
                preview_y,
                max(100, w - 48),
                79,
                accent=_arcade_status_colour(next_table, self.plugin.call),
            )
            _arcade_eyebrow(
                canvas, 39, preview_y + 10, "CONTINUE PLAYING", ARCADE["mint"]
            )
            canvas.text_colour(ARCADE["text"])
            canvas.font(14, bold=True)
            canvas.text(39, preview_y + 29, next_table.get("game", "Game")[:28])
            _arcade_eyebrow(
                canvas,
                39,
                preview_y + 54,
                (self._status(next_table) + "  ·  OPEN TABLE →")[:65],
            )
            self.home_session_hitboxes.append(
                (24, preview_y, max(100, w - 48), 79, next_table["id"])
            )

    def _paint_game(self, canvas, row, tab):
        """Radio Arcade's game-room identity surrounding Ragtime's controls."""
        info = self._engine().registry.by_id(row["game_id"])
        width = canvas.width
        _arcade_brand_mark(canvas, 22, 12, 24)
        _arcade_eyebrow(
            canvas, 56, 14, "RADIO ARCADE  /  LIVE GAME TABLE", ARCADE["violet"]
        )
        canvas.text_colour(ARCADE["text"])
        canvas.font(22, bold=True)
        canvas.text(22, 36, info.name[: max(11, int((width - 48) / 12))])
        players = row.get("players", [])
        if players:
            _arcade_eyebrow(
                canvas,
                24,
                63,
                ("  vs  ".join(players))[: max(12, int((width - 48) / 7.1))],
            )
        # Match the source UI's turn banner: mint for actions, violet while
        # waiting, amber for radio confirmation. The copy is derived only
        # from the authoritative session, never an optimistic local turn.
        status_color = (
            _arcade_status_colour(row, self.plugin.call)
            if not row.get("pending_action")
            else ARCADE["amber"]
        )
        _arcade_panel(
            canvas,
            22,
            87,
            max(100, width - 44),
            35,
            accent=status_color,
            selected=True,
            radius=7,
        )
        banner = (
            "MOVE PENDING · AWAIT RADIO CONFIRMATION"
            if row.get("pending_action")
            else self._status(row).upper()
        )
        canvas.text_colour(status_color)
        canvas.font(12, bold=True)
        canvas.text(37, 97, banner[: max(12, int((width - 104) / 7.0))])
        if width >= 465:
            _arcade_eyebrow(
                canvas,
                width - 34,
                101,
                "REV %s" % row.get("revision", 0),
                ARCADE["muted"],
            )
        self.hitboxes.pop(tab, None)
        if row["status"] not in ("active", "finished"):
            self._paint_waiting(canvas, row)
            return
        game = info.key
        if game in NATIVE_GRIDS:
            self._paint_grid(canvas, row, tab, game)
        elif game == "nim":
            self._paint_nim(canvas, row, tab)
        elif game == "hexxagon":
            self._paint_hex(canvas, row, tab)
        elif game == "signal-siege":
            self._paint_siege(canvas, row, tab)
        else:
            self._paint_game_summary(canvas, row, info)

    def _paint_waiting(self, canvas, row):
        width = canvas.width
        x, y, w = 24, 158, max(120, width - 48)
        _arcade_panel(canvas, x, y, w, 149, accent=ARCADE["violet"])
        title = (
            "A CHALLENGER APPROACHES"
            if row["status"] == "invited"
            else "WAITING FOR STATIONS"
            if row["status"] == "lobby"
            else "CONNECTING THE TABLE"
            if row["status"] == "joining"
            else "TABLE NOT STARTED"
        )
        _arcade_eyebrow(canvas, x + 19, y + 14, "THE NEXT MOVE", ARCADE["violet"])
        canvas.text_colour(ARCADE["text"])
        canvas.font(17, bold=True)
        canvas.text(x + 19, y + 38, title)
        players = ", ".join(row.get("players", []) + row.get("invited", []))
        canvas.font(12)
        canvas.text_colour(ARCADE["muted"])
        canvas.text(x + 19, y + 72, (players or "No other stations yet")[:57])
        if row["status"] == "invited":
            prompt = "ACCEPT INVITATION in the toolbar to join this game."
        elif row["status"] == "joining":
            prompt = "Your acceptance is on the radio. Awaiting the dealer."
        else:
            prompt = "Use INVITE / START in the toolbar when your table is ready."
        canvas.text(x + 19, y + 101, prompt[: max(20, int((w - 36) / 6))])

    def _paint_grid(self, canvas, row, tab, game):
        view = row.get("view") or {}
        columns, rows = view.get("width"), view.get("height")
        if not isinstance(columns, int) or not isinstance(rows, int):
            return
        geometry = grid_geometry(canvas.width, canvas.height, columns, rows)
        if geometry is None:
            canvas.text_colour(ARCADE["muted"])
            canvas.font(14)
            canvas.text(24, 135, "Expand the tab to see the board.")
            return
        ox, oy, cell, _, _ = geometry
        self.hitboxes[tab] = {
            "kind": "grid",
            "sid": row["id"],
            "revision": row.get("revision"),
            "geometry": geometry,
        }
        cells = view.get("cells", [])
        if len(cells) != columns * rows:
            return
        if game == "connect-four":
            board_w, board_h = columns * cell, rows * cell
            canvas.brush("#1e334a")
            canvas.pen(None)
            canvas.rect(ox - 8, oy - 8, board_w + 16, board_h + 16, radius=12)
        for index, mark in enumerate(cells):
            r, c = divmod(index, columns)
            x, y = ox + c * cell, oy + r * cell
            if game == "connect-four":
                canvas.brush("#0c1929")
                canvas.pen(None)
                canvas.circle(x + cell / 2, y + cell / 2, cell * 0.39)
            else:
                canvas.brush(
                    ARCADE["raised"] if (r + c) % 2 == 0 else ARCADE["surface"]
                )
                canvas.pen(ARCADE["muted"], 1)
                canvas.rect(x + 1, y + 1, cell - 2, cell - 2, radius=5)
            if mark == "X":
                canvas.pen(ARCADE["mint"], max(3, cell * 0.085), cap="round")
                inset = cell * 0.28
                canvas.line(x + inset, y + inset, x + cell - inset, y + cell - inset)
                canvas.line(x + cell - inset, y + inset, x + inset, y + cell - inset)
            elif mark == "O":
                canvas.brush(None)
                canvas.pen(ARCADE["amber"], max(3, cell * 0.085))
                canvas.circle(x + cell / 2, y + cell / 2, cell * 0.25)
        canvas.text_colour(ARCADE["muted"])
        canvas.font(12)
        if row["status"] == "active":
            canvas.text(
                canvas.width / 2,
                oy + rows * cell + 20,
                "Click a square" if game == "tic-tac-toe" else "Click a column to drop",
                anchor="n",
            )
        if view.get("winner"):
            canvas.text(
                canvas.width / 2,
                oy + rows * cell + 42,
                "%s wins" % view["winner"],
                anchor="n",
            )
        elif view.get("draw"):
            canvas.text(canvas.width / 2, oy + rows * cell + 42, "Draw", anchor="n")

    def _paint_nim(self, canvas, row, tab):
        view = row.get("view") or {}
        piles = view.get("piles", [])
        if len(piles) != 4:
            return
        width, height = canvas.width, canvas.height
        margin, top, bottom = 44, 155, height - 58
        col_w = max(1, (width - 2 * margin) / 4)
        max_pile = max(1, max(piles))
        gap = min(25.0, max(12.0, (bottom - top) / (max_pile + 1)))
        radius = min(13.0, col_w * 0.17, gap * 0.34)
        rects = []
        selected = self.nim_pile.get(tab)
        for index, count in enumerate(piles):
            cx = margin + col_w * (index + 0.5)
            rects.append((cx - col_w * 0.43, top - 16, col_w * 0.86, bottom - top + 38))
            canvas.text_colour(ARCADE["text"])
            canvas.font(13, bold=True)
            canvas.text(cx, top - 10, "Pile %d" % (index + 1), anchor="s")
            for stone in range(count):
                cy = bottom - radius - stone * gap
                canvas.brush(GAME_ACCENTS["nim"] if index != selected else "#d69b36")
                canvas.pen(None)
                canvas.circle(cx, cy, radius)
                canvas.brush(ARCADE["raised"])
                canvas.pen(None)
                canvas.ellipse(
                    cx - radius * 0.52, cy - radius * 0.65, radius * 0.9, radius * 0.38
                )
            canvas.text_colour(ARCADE["muted"])
            canvas.font(11)
            canvas.text(cx, bottom + 17, "%d stones" % count, anchor="n")
        self.hitboxes[tab] = {
            "kind": "nim",
            "sid": row["id"],
            "revision": row.get("revision"),
            "rects": rects,
        }
        if selected is not None and 0 <= selected < len(piles):
            canvas.text_colour(ARCADE["text"])
            canvas.font(13, bold=True)
            canvas.text(
                width / 2,
                116,
                "Pile %d selected  ·  Choose how many stones to take below"
                % (selected + 1),
                anchor="n",
            )
        else:
            canvas.text_colour(ARCADE["muted"])
            canvas.font(13)
            canvas.text(width / 2, 116, "Select a pile to make your move", anchor="n")

    def _paint_hex(self, canvas, row, tab):
        view = row.get("view") or {}
        cells = view.get("cells", [])
        centres, radius = hex_geometry(canvas.width, canvas.height, cells)
        if not centres:
            canvas.text_colour(ARCADE["muted"])
            canvas.font(14)
            canvas.text(24, 135, "Expand the tab to see the board.")
            return
        selected = self.hex_source.get(tab)
        legal = [tuple(move) for move in view.get("legal_moves", [])]
        self.hitboxes[tab] = {
            "kind": "hex",
            "sid": row["id"],
            "revision": row.get("revision"),
            "centres": centres,
            "radius": radius,
            "legal": legal,
        }
        scores = view.get("scores", {})
        canvas.text_colour(ARCADE["muted"])
        canvas.font(12)
        canvas.text(
            24,
            116,
            "You %s  ·  Opponent %s  ·  Click a piece, then a highlighted destination"
            % (
                scores.get(self.plugin.call, 0),
                sum(scores.values()) - scores.get(self.plugin.call, 0),
            ),
        )
        for cell in cells:
            cell_id = cell["id"]
            cx, cy = centres[cell_id]
            owner = cell.get("owner", 0)
            is_source = cell_id == selected
            is_target = selected is not None and any(
                a == selected and b == cell_id for a, b in legal
            )
            mine = (
                row["players"].index(self.plugin.call) + 1
                if self.plugin.call in row["players"]
                else 1
            )
            if owner == mine:
                fill = ARCADE["mint"]
            elif owner:
                fill = ARCADE["violet"]
            else:
                fill = ARCADE["raised"]
            canvas.brush(fill)
            canvas.pen(
                ARCADE["amber"]
                if is_target
                else "#ffffff"
                if is_source
                else ARCADE["muted"],
                3 if is_target or is_source else 1.0,
            )
            points = [
                (
                    cx + radius * cos(pi / 6 + i * pi / 3),
                    cy + radius * sin(pi / 6 + i * pi / 3),
                )
                for i in range(6)
            ]
            canvas.polygon(points)
            if owner:
                canvas.brush(None)
                canvas.pen("#ffffff", max(1.5, radius * 0.11))
                canvas.circle(cx, cy, radius * 0.47)
        if view.get("winner"):
            canvas.text(
                canvas.width / 2,
                canvas.height - 22,
                "%s wins" % view["winner"],
                anchor="s",
            )

    def _paint_siege(self, canvas, row, tab):
        view = row.get("view") or {}
        width = canvas.width
        x, y, w, h = 28, 144, max(180, width - 56), 74
        canvas.brush(ARCADE["raised"])
        canvas.pen(None)
        canvas.rect(x, y, w, h, radius=10)
        canvas.text_colour(ARCADE["text"])
        canvas.font(16, bold=True)
        canvas.text(
            x + 16,
            y + 12,
            "INTERFERENCE CORE  ·  WAVE %s / %s"
            % (view.get("wave", 1), view.get("waves", 3)),
        )
        canvas.font(12)
        canvas.text_colour(ARCADE["muted"])
        canvas.text(
            x + 16,
            y + 39,
            "Boss integrity  %s / %s"
            % (view.get("boss_hp", 0), view.get("boss_max_hp", 0)),
        )
        bar_x, bar_y, bar_w = x + 180, y + 43, max(40, w - 205)
        canvas.brush(ARCADE["surface"])
        canvas.rect(bar_x, bar_y, bar_w, 10, radius=5)
        ratio = _clamp(
            view.get("boss_hp", 0) / max(1, view.get("boss_max_hp", 1)), 0, 1
        )
        canvas.brush(ARCADE["red"])
        canvas.rect(bar_x, bar_y, bar_w * ratio, 10, radius=5)
        stations = view.get("stations", [])
        gap = 12
        card_w = max(100, (w - gap * (len(stations) - 1)) / max(1, len(stations)))
        for i, station in enumerate(stations):
            sx = x + i * (card_w + gap)
            sy = y + h + 20
            canvas.brush(ARCADE["raised"])
            canvas.pen(None)
            canvas.rect(sx, sy, card_w, 105, radius=9)
            canvas.text_colour(ARCADE["text"])
            canvas.font(13, bold=True)
            canvas.text(sx + 12, sy + 12, station["callsign"][:12])
            canvas.font(11)
            canvas.text_colour(ARCADE["muted"])
            canvas.text(
                sx + 12, sy + 36, "HP  %s / %s" % (station["hp"], station["max_hp"])
            )
            canvas.text(sx + 12, sy + 56, "Shield  %s" % station["shield"])
            canvas.text(sx + 12, sy + 76, "Focus  %s" % station["focus"])
        phase = view.get("phase", "battle").upper()
        canvas.text_colour(ARCADE["text"])
        canvas.font(14, bold=True)
        canvas.text(
            width / 2,
            y + h + 148,
            "DRAFT A CARD" if phase == "DRAFT" else "TEAM BATTLE",
            anchor="n",
        )
        canvas.text_colour(ARCADE["muted"])
        canvas.font(12)
        canvas.text(
            width / 2,
            y + h + 170,
            "Choose a card and target below."
            if phase == "BATTLE"
            else "Choose a reward below to prepare for the next wave.",
            anchor="n",
        )
        if view.get("result"):
            canvas.text(width / 2, y + h + 196, view["result"].upper(), anchor="n")

    def _paint_game_summary(self, canvas, row, info):
        view = row.get("view") or {}
        y = 150
        canvas.brush(ARCADE["raised"])
        canvas.pen(None)
        canvas.rect(24, y, max(120, canvas.width - 48), 180, radius=10)
        canvas.text_colour(ARCADE["text"])
        canvas.font(17, bold=True)
        canvas.text(42, y + 22, info.name)
        canvas.font(13)
        canvas.text_colour(ARCADE["muted"])
        details = []
        for key in ("phase", "round", "wave", "map_name", "turn"):
            if view.get(key) is not None:
                details.append("%s: %s" % (key.replace("_", " ").title(), view[key]))
        if row.get("last_move"):
            details.append("Last move: " + row["last_move"].get("description", ""))
        _arcade_eyebrow(
            canvas,
            42,
            y + 53,
            "SPECIALIZED GAME CONTROLS  ·  OPEN FULL GAME IN TOOLBAR",
            ARCADE["violet"],
        )
        for index, line in enumerate(guide_for(info.key)[:2]):
            canvas.text(
                42, y + 79 + index * 24, line[: max(16, int((canvas.width - 85) / 6.8))]
            )
        if details:
            canvas.text(
                42,
                y + 143,
                "  ·  ".join(details)[: max(16, int((canvas.width - 85) / 6.8))],
            )

    def _session_for_hit(self, tab, hit):
        row = self._session(hit.get("sid"))
        if (
            not row
            or row.get("revision") != hit.get("revision")
            or row["status"] != "active"
            or row.get("current_player") != self.plugin.call
            or row.get("pending_action")
        ):
            return None
        return row

    def pointer(self, e):
        if e.what != "down" or e.button != "left":
            return
        if e.tab == LOBBY:
            for x, y, w, h, sid in self.home_session_hitboxes:
                if x <= e.x <= x + w and y <= e.y <= y + h:
                    self.show_game(sid)
                    return
            for x, y, w, h, game in self.home_hitboxes.get(LOBBY, []):
                if x <= e.x <= x + w and y <= e.y <= y + h:
                    self._create(game)
                    return
            return
        hit = self.hitboxes.get(e.tab)
        if not hit:
            return
        row = self._session_for_hit(e.tab, hit)
        if row is None:
            return
        game = self._engine().registry.by_id(row["game_id"]).key
        if hit["kind"] == "grid":
            action = grid_action(game, row.get("view"), hit["geometry"], e.x, e.y)
            if action is not None:
                self._perform(self._engine().legal_action, hit["sid"], action)
        elif hit["kind"] == "nim":
            for index, (x, y, w, h) in enumerate(hit["rects"]):
                if x <= e.x <= x + w and y <= e.y <= y + h:
                    piles = (row.get("view") or {}).get("piles", [])
                    if index < len(piles) and piles[index] > 0:
                        self.nim_pile[e.tab] = index
                        self.nim_amount[e.tab] = _clamp(
                            self.nim_amount.get(e.tab, 1), 1, piles[index]
                        )
                    else:
                        self.nim_pile.pop(e.tab, None)
                    self._layout(e.tab, self._game_layout(row, e.tab))
                    self.plugin.refresh(e.tab)
                    return
        elif hit["kind"] == "hex":
            cell_id = hex_cell_at(hit["centres"], hit["radius"], e.x, e.y)
            if cell_id is None:
                return
            legal = hit["legal"]
            selected = self.hex_source.get(e.tab)
            if selected is not None and (selected, cell_id) in legal:
                self._perform(
                    self._engine().legal_action,
                    hit["sid"],
                    pack_hex_move(selected, cell_id),
                )
                self.hex_source.pop(e.tab, None)
                return
            own = next(
                (
                    c
                    for c in row["view"].get("cells", [])
                    if c["id"] == cell_id
                    and c["owner"] == (row["players"].index(self.plugin.call) + 1)
                ),
                None,
            )
            if own and any(source == cell_id for source, _ in legal):
                self.hex_source[e.tab] = cell_id
            else:
                self.hex_source.pop(e.tab, None)
            self.plugin.refresh(e.tab)

    def closed(self, tab):
        # Closing a tab is not the same as reading its messages. Preserve its
        # unread count so it is still visible when the table is reopened.
        self._forget(tab)
