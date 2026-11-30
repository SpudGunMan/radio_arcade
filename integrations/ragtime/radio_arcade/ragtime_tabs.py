"""Radio Arcade's native Ragtime tabs, using the API v1.2 canvas/control RPCs.

The existing ArcadeService owns all session state and radio traffic. No extra
KISS, modem or socket is opened here. Full desktop/browser UI remains available
for games whose richer controls do not fit Ragtime's simple canvas.
"""
from __future__ import annotations

try:
    from ragtime_plugin import ui
except ImportError:  # Running against the original API v1 SDK / old Ragtime.
    ui = None


LOBBY = "arcade"
GAMES = ("tic-tac-toe", "connect-four", "nim", "open-word-tiles",
         "battleship-classic", "scorched-earth")
NATIVE_GRIDS = {"tic-tac-toe", "connect-four"}
MAX_GAME_TABS = 7  # Ragtime allows 8 plugin tabs, including the lobby.


def grid_geometry(width, height, columns, rows):
    """Return a centered, bounded board rectangle in canvas coordinates."""
    if width <= 0 or height <= 0 or columns <= 0 or rows <= 0:
        return None
    area_w = max(0.0, width - 36.0)
    area_h = max(0.0, height - 180.0)
    cell = min(area_w / columns, area_h / rows, 76.0)
    if cell < 12:
        return None
    return ((width - columns * cell) / 2, 106.0, cell, columns, rows)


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


class NativeArcadeTabs:
    """A lobby and up to seven independently closeable game tabs."""

    def __init__(self, plugin, bridge):
        self.plugin, self.bridge = plugin, bridge
        self.enabled = ui is not None and all(hasattr(plugin, method) for method in (
            "on_paint", "on_pointer", "on_control", "on_tab_closed", "open_tab"))
        self.opened = set()
        self.sent = {}
        self.selected = None
        self.drafts = {}
        self.hitboxes = {}
        self._last_error = ""
        if self.enabled:
            plugin.on_paint(self.paint)
            plugin.on_pointer(self.pointer)
            plugin.on_control(self.control)
            plugin.on_tab_closed(self.closed)

    def available(self):
        return bool(self.enabled and getattr(self.plugin, "ready", False)
                    and getattr(self.plugin, "has_tabs", False))

    def ready(self):
        if self.available():
            self.show_lobby(focus=False)

    def station_changed(self):
        for tab in list(self.opened):
            if tab != LOBBY:
                self.plugin.close_tab(tab)
                self._forget(tab)
        self.selected = None
        self.changed()

    def _engine(self):
        return self.bridge.engine

    def _sessions(self):
        engine = self._engine()
        return [row for row in engine.sessions() if not row.get("archived")] if engine else []

    def _session(self, sid):
        try:
            return self._engine().session(sid) if self._engine() else None
        except (KeyError, ValueError):
            return None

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

    def _forget(self, tab):
        self.opened.discard(tab)
        self.sent.pop(tab, None)
        self.drafts.pop(tab, None)
        self.hitboxes.pop(tab, None)

    def show_lobby(self, focus=True):
        if not self.available():
            return False
        self._layout(LOBBY, self._lobby_layout(), focus=focus)
        return True

    def show_game(self, sid, focus=True):
        if not self.available():
            return False
        row = self._session(sid)
        if row is None:
            return self.show_lobby(focus)
        tab = "game:" + str(sid)
        if tab not in self.opened and len(self.opened) >= MAX_GAME_TABS + 1:
            self._error("Ragtime allows at most eight Radio Arcade tabs. Close a table first.")
            return self.show_lobby(focus)
        self._layout(tab, self._game_layout(row, tab), focus=focus)
        return True

    def changed(self, sid=None, name=None):
        """Called on the plugin thread, never on ArcadeService's worker thread."""
        if not self.available():
            return
        if LOBBY in self.opened:
            self._layout(LOBBY, self._lobby_layout())
        for tab in tuple(self.opened):
            if not tab.startswith("game:"):
                continue
            row = self._session(tab[5:])
            if row is None:
                self.plugin.close_tab(tab)
                self._forget(tab)
            else:
                self._layout(tab, self._game_layout(row, tab))
                self.plugin.refresh(tab)

    def _status(self, row):
        status = row.get("status", "unknown")
        if status == "active":
            next_call = row.get("current_player")
            if next_call:
                return ("Your move" if next_call == self.plugin.call else
                        "Waiting for " + next_call)
        if status == "invited":
            return "Invitation pending"
        if status == "joining":
            return "Acceptance awaiting radio confirmation"
        if status == "finished":
            view = row.get("view") or {}
            if view.get("winner"):
                return str(view["winner"]) + " won"
            return "Game finished"
        return status.replace("_", " ").title()

    def _lobby_layout(self):
        sessions = self._sessions()
        ids = {row["id"] for row in sessions}
        if self.selected not in ids:
            self.selected = None
        rows = []
        for row in sessions[:200]:
            others = [call for call in row.get("players", []) + row.get("invited", [])
                      if call != self.plugin.call]
            label = "%s  ·  %s  ·  %s" % (row.get("game", "Game"),
                    ", ".join(others) or "Open table", self._status(row))
            rows.append(ui.row(row["id"], label[:180]))
        selected = next((s for s in sessions if s["id"] == self.selected), None)
        can_accept = bool(selected and selected["status"] == "invited"
                          and selected["coordinator"] != self.plugin.call)
        return {
            "title": "Radio Arcade",
            "toolbar": [ui.button("new", "New game..."),
                        ui.button("open", "Open table", enabled=selected is not None),
                        ui.button("accept", "Accept invite", enabled=can_accept),
                        ui.button("refresh", "Refresh"),
                        ui.stretch(), ui.button("full", "Full Arcade UI")],
            "side": [ui.label("Games and invitations"),
                     ui.rows("sessions", rows, value=self.selected)] if rows else
                    [ui.label("No games yet. Choose New game to invite another station."),
                     ui.label("Invitations received over Ragtime will appear here.")],
            "status": ("%s · %d table%s · %d invitation%s" %
                       (self.plugin.call or "No callsign", len(sessions),
                        "" if len(sessions) == 1 else "s",
                        sum(1 for s in sessions if s["status"] in ("invited", "joining")),
                        "" if sum(1 for s in sessions if s["status"] in ("invited", "joining")) == 1 else "s")),
            "canvas": None,
        }

    def _game_layout(self, row, tab):
        sid = row["id"]
        state = row["status"]
        me = self.plugin.call
        can_accept = state == "invited" and row.get("coordinator") != me
        can_start = state == "lobby" and row.get("coordinator") == me and (
            len(row.get("players", [])) >= 2 and not row.get("invited"))
        can_play = state == "active" and row.get("current_player") == me and not row.get("pending_action")
        try:
            history = self._engine().chat_history(sid)[-12:]
        except (KeyError, ValueError):
            history = []
        chat = [ui.row(str(i), ("%s: %s" % (msg.get("sender", "?"), msg.get("body", "")))[:170])
                for i, msg in enumerate(history)]
        chat_controls = [ui.label("Players: " + ", ".join(row.get("players", [])))]
        if chat:
            chat_controls += [ui.label("Table chat"), ui.rows("chat-history", chat)]
        else:
            chat_controls += [ui.label("No table chat yet")]
        title = row.get("game", "Radio Arcade")
        return {
            "title": title[:68],
            "toolbar": [ui.button("lobby", "All games"),
                        ui.button("accept", "Accept", enabled=can_accept),
                        ui.button("start", "Start", enabled=can_start),
                        ui.button("sync", "Sync", enabled=state in ("active", "finished", "joining")),
                        ui.button("resend", "Resend", enabled=bool(row.get("pending_action"))),
                        ui.stretch(),
                        ui.button("full", "Full UI")],
            "side": chat_controls,
            "bottom": [ui.entry("chat-input", value=self.drafts.get(tab, ""),
                                placeholder="Message to the table", max=160, live=True,
                                enabled=state in ("active", "finished", "lobby")),
                       ui.button("send-chat", "Send", enabled=bool(self.drafts.get(tab, "").strip()))],
            "status": "%s · Rev %s · %s%s" % (
                sid, row.get("revision", 0), self._status(row),
                " · Move pending" if row.get("pending_action") else ""),
            "canvas": ui.canvas(background="@window", keys=True),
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

    def _create(self):
        if not self._engine():
            return
        options = [ui.option(key, name) for key, name in
                   (("tic-tac-toe", "Tic-tac-toe"), ("connect-four", "Connect Four"),
                    ("nim", "Nim"), ("open-word-tiles", "Open Word Tiles"),
                    ("battleship-classic", "Battleship"), ("scorched-earth", "Scorched Earth"))]
        self.plugin.ask("Invite a station", fields=[
            ui.text_field("peer", "Callsign to invite", max=10),
            ui.choice_field("game", options, value="tic-tac-toe", label="Game"),
        ], text="Send a game invitation through Ragtime. The other station can accept in its Arcade tab.",
            ok="Send invitation", tab=LOBBY, on_answer=self._created)

    def _created(self, values):
        if values is None:
            return
        try:
            peer = str(values.get("peer", "")).strip().upper()
            if not peer:
                raise ValueError("Enter the other station's callsign")
            game = values.get("game", "tic-tac-toe")
            if game not in GAMES:
                raise ValueError("Unknown game selection")
            sid = self._engine().create_game(game, peer=peer)
            self.show_game(sid)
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
            elif control == "sessions":
                self.selected = str(value) if value else None
                if what == "open" and self.selected:
                    self.show_game(self.selected)
                self._layout(LOBBY, self._lobby_layout())
            elif control == "open" and self.selected:
                self.show_game(self.selected)
            elif control == "accept" and self.selected:
                self._perform(self._engine().accept_invite, self.selected)
                self.show_game(self.selected)
            return
        if not tab.startswith("game:"):
            return
        sid = tab[5:]
        row = self._session(sid)
        if row is None:
            return
        if control == "lobby":
            self.show_lobby()
        elif control == "accept":
            if row["status"] == "invited" and row.get("coordinator") != self.plugin.call:
                self._perform(self._engine().accept_invite, sid)
        elif control == "start":
            if row["status"] == "lobby" and row.get("coordinator") == self.plugin.call:
                self._perform(self._engine().start_game, sid)
        elif control == "sync":
            if row["status"] in ("active", "finished", "joining"):
                self._perform(self._engine().request_sync, sid)
        elif control == "resend":
            if row.get("pending_action"):
                self._perform(self._engine().resend_pending_action, sid)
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
        if tab not in self.opened or not tab.startswith("game:"):
            return
        sid = tab[5:]
        row = self._session(sid)
        if not row:
            return
        game = self._engine().registry.by_id(row["game_id"]).key
        view = row.get("view")
        canvas.text_colour("@text")
        canvas.font(20, bold=True)
        canvas.text(18, 15, row.get("game", "Radio Arcade"))
        canvas.font(13)
        canvas.text(18, 49, self._status(row))
        canvas.text(18, 72, " vs ".join(row.get("players", [])))
        self.hitboxes.pop(tab, None)
        if row["status"] != "active" and row["status"] != "finished":
            canvas.font(15)
            canvas.text(18, 135, ("Accept the invitation to start." if row["status"] == "invited"
                                  else "Waiting for players / radio confirmation."))
            return
        if game not in NATIVE_GRIDS or not isinstance(view, dict):
            canvas.font(15)
            canvas.text(18, 135, "This game's controls are in the full Radio Arcade UI.")
            canvas.text(18, 170, "Use Full UI in the toolbar to play.")
            return
        columns, rows = view.get("width"), view.get("height")
        if not isinstance(columns, int) or not isinstance(rows, int):
            return
        geometry = grid_geometry(canvas.width, canvas.height, columns, rows)
        if geometry is None:
            canvas.text(18, 120, "Expand the tab to see the board.")
            return
        ox, oy, cell, _, _ = geometry
        self.hitboxes[tab] = (sid, row.get("revision"), geometry)
        cells = view.get("cells", [])
        if len(cells) != columns * rows:
            return
        canvas.pen("@grey", 1)
        for i, mark in enumerate(cells):
            r, c = divmod(i, columns)
            x, y = ox + c * cell, oy + r * cell
            canvas.brush("@face" if (r + c) % 2 == 0 else "@window")
            canvas.rect(x + 1, y + 1, cell - 2, cell - 2, radius=4)
            if mark == "X":
                canvas.pen("#3299cf", max(3, cell * 0.085), cap="round")
                inset = cell * 0.28
                canvas.line(x + inset, y + inset, x + cell - inset, y + cell - inset)
                canvas.line(x + cell - inset, y + inset, x + inset, y + cell - inset)
                canvas.pen("@grey", 1)
            elif mark == "O":
                canvas.brush(None)
                canvas.pen("#e3a33b", max(3, cell * 0.085))
                canvas.circle(x + cell / 2, y + cell / 2, cell * 0.24)
                canvas.pen("@grey", 1)
        canvas.text_colour("@grey")
        canvas.font(12)
        if row["status"] == "active":
            canvas.text(canvas.width / 2, oy + rows * cell + 20,
                        "Click a square" if game == "tic-tac-toe" else "Click a column to drop",
                        anchor="n")
        if view.get("winner"):
            canvas.text(canvas.width / 2, oy + rows * cell + 42,
                        "%s wins" % view["winner"], anchor="n")

    def pointer(self, e):
        if (e.what != "down" or e.button != "left" or
                e.tab not in self.hitboxes):
            return
        sid, revision, geometry = self.hitboxes[e.tab]
        row = self._session(sid)
        if (not row or row.get("revision") != revision or row["status"] != "active"
                or row.get("current_player") != self.plugin.call or row.get("pending_action")):
            return
        game = self._engine().registry.by_id(row["game_id"]).key
        action = grid_action(game, row.get("view"), geometry, e.x, e.y)
        if action is not None:
            self._perform(self._engine().legal_action, sid, action)

    def closed(self, tab):
        self._forget(tab)
