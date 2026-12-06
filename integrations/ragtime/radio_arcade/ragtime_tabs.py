"""First-party-feeling native Ragtime UI for Radio Arcade.

Ragtime owns the window, controls, theme and radio. ArcadeService owns every
session and game rule. This module only presents those sessions and proposes
moves; ArcadeService remains the authority that validates and transmits them.
"""

from __future__ import annotations

import time

from math import cos, pi, sin, sqrt
from types import SimpleNamespace

try:
    from ragtime_plugin import ui, linear, radial
except ImportError:  # Running against an older SDK without native tabs.
    ui = None
    linear = radial = None

from .game_guides import guide_for
from .games.hexxagon import pack_move as pack_hex_move
from .games.signal_siege import pack_play, pack_draft

LOBBY = "arcade"
# Local Globus solo mode is intentionally *not* an RF/GameRegistry game. The
# library knows about it, while CQ matching and invitations continue to use
# only the actual radio game catalog.
GEO_LIBRARY_KEY = "globus-geography"
GEO_LIBRARY_ENTRY = SimpleNamespace(
    key=GEO_LIBRARY_KEY, name="Globus Geography · Solo",
    min_players=1, max_players=1,
)
MAX_GAME_TABS = 7  # Ragtime allows eight plugin tabs, including the lobby.
NATIVE_GAMES = frozenset(
    {"tic-tac-toe", "connect-four", "nim", "hexxagon", "signal-siege", "dots-and-boxes", "uno", "poker", "world-conquest", "wayfarer"}
)
NATIVE_GRIDS = frozenset({"tic-tac-toe", "connect-four"})
LOBBY_FILTERS = (
    ("all", "All"),
    ("active", "In play"),
    ("turn", "My turn"),
    ("waiting", "Waiting"),
    ("invites", "Invitations"),
    ("history", "History"),
    ("hidden", "Tables set aside"),
)
LOBBY_METRICS = (
    ("active", "IN PLAY", "#00f5c4"),
    ("turn", "MY TURN", "#b9a8fc"),
    ("waiting", "WAITING", "#7dd3fc"),
    ("invites", "INVITATIONS", "#fbbf24"),
    ("history", "HISTORY", "#7d9dbd"),
)
LOBBY_VIEWS = (("tables", "Tables"), ("games", "Game library"),
               ("match", "Find players"), ("scores", "High scores"))
GAME_PANELS = (
    ("overview", "Overview"),
    ("moves", "Moves"),
    ("chat", "Chat"),
    ("guide", "How to play"),
)
GAME_COPY = {
    GEO_LIBRARY_KEY: "Find countries, capitals, callsign prefixes and DXCC entities on Globus. No RF to play.",
    "tic-tac-toe": "A quick three-in-a-row duel.",
    "connect-four": "Drop discs and connect four.",
    "nim": "Take stones; avoid the last move.",
    "open-word-tiles": "Build words and score premium squares.",
    "battleship-classic": "Deploy a fleet and find the enemy.",
    "scorched-earth": "Artillery, terrain and tactical shots.",
    "hexxagon": "Clone, jump and convert the board.",
    "signal-siege": "Cooperative card combat against interference.",
    "sea-warfare": "A tactical naval battle with special abilities.",
    "poker": "Draw, Hold'em or Omaha · tournament chips, private-looking hands.",
    "dots-and-boxes": "Connect dots, claim boxes, and earn extra turns.",
    "uno": "Match a color or number, play special cards, and go out first.",
    "world-conquest": "Build armies and conquer a shared map one action at a time.",
    "wayfarer": "Explore a seed-built world locally, then sync discoveries.",
    "pico8-cartridge": "Play a compatible cartridge from the full game window.",
    "external-game": "Use a linked external game from the full client.",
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
    GEO_LIBRARY_KEY: "🌐",
    "tic-tac-toe": "✕○",
    "connect-four": "●四",
    "nim": "◆",
    "open-word-tiles": "▤",
    "battleship-classic": "⚓",
    "sea-warfare": "⚔",
    "scorched-earth": "✷",
    "hexxagon": "⬡",
    "signal-siege": "▤",
    "poker": "♠",
    "dots-and-boxes": "▦",
    "uno": "🃏",
    "world-conquest": "🌍",
    "wayfarer": "🧭",
    "pico8-cartridge": "👾",
    "external-game": "🕹",
}
GAME_ACCENTS = {
    GEO_LIBRARY_KEY: ARCADE["blue"],
    "tic-tac-toe": ARCADE["mint"],
    "connect-four": ARCADE["amber"],
    "nim": "#61dfb8",
    "open-word-tiles": ARCADE["violet"],
    "battleship-classic": ARCADE["blue"],
    "scorched-earth": "#fb923c",
    "hexxagon": ARCADE["violet"],
    "signal-siege": ARCADE["mint"],
    "sea-warfare": ARCADE["blue"],
    "poker": ARCADE["amber"],
    "dots-and-boxes": ARCADE["violet"],
    "uno": "#fb7185",
    "world-conquest": "#fb923c",
    "wayfarer": ARCADE["mint"],
    "pico8-cartridge": ARCADE["blue"],
    "external-game": ARCADE["violet"],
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


def _native_wrapped_blocks(text, *, width=29, first_indent="", rest_indent=""):
    """Readable multiline wxStaticText, not a single-line native list row.

    Ragtime's list control is a wxListBox and never wraps. Native labels do
    accept explicit newlines, but Ragtime limits each label to 200 UTF-8
    bytes. Split long paragraphs into several bounded labels; the side pane
    itself scrolls. A conservative width fits the default narrow sidebar.
    """
    from textwrap import wrap

    paragraphs = str(text).splitlines() or [""]
    lines = []
    for index, paragraph in enumerate(paragraphs):
        if not paragraph.strip():
            if lines:
                lines.append("")
            continue
        lines.extend(wrap(paragraph, width=width,
                          initial_indent=first_indent if index == 0 else rest_indent,
                          subsequent_indent=rest_indent,
                          break_long_words=True, break_on_hyphens=False))
    if not lines:
        return ("",)
    chunks = []
    current = []
    for line in lines:
        joined = "\n".join(current + [line])
        if current and (len(current) >= 4 or len(joined.encode("utf-8")) > 180):
            chunks.append("\n".join(current))
            current = [line]
        else:
            current.append(line)
    if current:
        chunks.append("\n".join(current))
    return tuple(chunks)


def _native_chat_rows(history, *, width=29):
    """Split read-only chat over distinct visible rows (wxListBox can't wrap)."""
    rows = []
    for i, message in enumerate(history):
        sentence = "%s: %s" % (message.get("sender", "?"), message.get("body", ""))
        segments = []
        for block in _native_wrapped_blocks(sentence, width=width):
            segments.extend(block.splitlines())
        for line_no, line in enumerate(segments):
            rows.append(ui.row("%d:%d" % (i, line_no), line))
    # Ragtime's list has a 2000-row cap. Retain the newest visible messages.
    return rows[-2000:]


def _arcade_fit(words, width, size=14, *, bold=False):
    """Conservatively elide captions within their *actual* canvas space.

    Canvas font sizes are device pixels, not CSS points. Previously several
    captions were painted at 10 px (barely 7 px cap height) and clipped using
    fixed character counts regardless of letter widths. This approximation
    costs no round-trip to Ragtime's asynchronous font-measure API, and keeps
    the callsign/match ID readable even in a narrow native tab.
    """
    words = str(words)
    if width <= 0:
        return ""
    def advance(ch):
        if ch in "ilI.,:'`!| ":
            factor = 0.33
        elif ch in "MW@%#":
            factor = 0.91
        elif ord(ch) >= 0x2e80:
            factor = 1.05
        elif ch.isupper():
            factor = 0.61
        elif ch.isdigit():
            factor = 0.62
        else:
            factor = 0.59
        return size * factor * (1.05 if bold else 1.0)
    if sum(advance(ch) for ch in words) <= width:
        return words
    reserve = advance("…") + 2
    result, used = [], 0
    for ch in words:
        amount = advance(ch)
        if used + amount + reserve > width:
            break
        result.append(ch)
        used += amount
    return "".join(result).rstrip() + "…" if result else "…"


def _arcade_eyebrow(canvas, x, y, words, colour=None, *, width=None):
    canvas.text_colour(colour or ARCADE["muted"])
    canvas.font(13, bold=True, family="sans")
    canvas.text(x, y, _arcade_fit(words, width, 13, bold=True)
                if width is not None else words)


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


HEX_GUIDE_Y = 137  # Status banner spans y=87..122; instructions go below.
HEX_BOARD_TOP = 169  # Reserve a full line of readable guidance before the board.


def hex_geometry(width, height, cells):
    """Fit Hexxagon's clickable board *below* the banner and instructions.

    Height can be extremely small if Ragtime's other panes are expanded.
    Never draw hit targets across the status/guide region or below the view.
    Replay passes a height reduced by its local playback strip.
    """
    footer = 22
    board_bottom = height - footer
    if width <= 80 or board_bottom - HEX_BOARD_TOP < 40 or not cells:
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
        (width - 64) / (max_x - min_x + 2),
        (board_bottom - HEX_BOARD_TOP) / (max_y - min_y + 2),
        27.0,
    )
    if radius < 5:
        return {}, 0.0
    mid_x, mid_y = width / 2, (HEX_BOARD_TOP + board_bottom) / 2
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


def _world_inside(poly, x, y):
    """Point-in-polygon for the local GeoJSON region canvas."""
    hit=False
    j=len(poly)-1
    for i,(ax,ay) in enumerate(poly):
        bx,by=poly[j]
        if (ay>y)!=(by>y):
            crossing=ax+(y-ay)*(bx-ax)/(by-ay)
            if x<crossing: hit=not hit
        j=i
    return hit


def _clamp(value, low, high):
    return max(low, min(high, value))


def _within(rect, x, y):
    left, top, width, height = rect
    return left <= x < left + width and top <= y < top + height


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
        self.match_game = "any"
        self.selected_cq = None
        self.cq_feedback = ""
        self.send_feedback = ""
        self.filter = "all"
        self.lobby_view = "tables"
        self.library_page = 0
        self.panels = {}
        self._gossip_tick_timer = None
        from .live_presentation import VoteMotion, AchievementFeed
        self._live_motion = VoteMotion()
        self._live_feed = AchievementFeed()
        self._live_timer = None
        self._live_follower = None
        self._live_auto_follow = False
        self._live_player = {'code':'','typing':'','choice':None,'challenge':None,
                             'game':None,'status':'Enter a game code or join a show · no RF yet',
                             'grid':'','remember':False,'submitted':False,'distance_opt_in':False}
        self.selected_move_revisions = {}
        self.dots_selected = {}
        # Unread chat is keyed by session, so it survives closing/reopening a
        # native tab. Opening the Chat panel clears that session's count.
        self.unread_chat = {}
        self.drafts = {}
        self.hitboxes = {}
        self.home_hitboxes = {}
        self.home_session_hitboxes = []
        # Canvas CTA hit targets are rebuilt on every paint, and validated
        # against the current session again on activation (never stale radio).
        self.action_hitboxes = {}
        self.action_hover = {}
        self.action_focus = {}
        self.action_pressed = {}
        self.nim_pile = {}
        self.nim_amount = {}
        self.hex_source = {}
        self.siege_card = {}
        self.siege_target = {}
        self.siege_reward = {}
        self.world_plan = {}
        self.wayfarer_drafts = {}
        self.poker_discards = {}
        self.uno_pages = {}
        self.uno_wild_choices = {}
        self.replays = {}  # tab -> confirmed snapshots, cursor, playback timer
        self.sync_feedback = {}  # tab -> manual request/reply status
        self._last_error = ""
        if self.enabled:
            plugin.on_paint(self.paint)
            plugin.on_pointer(self.pointer)
            if hasattr(plugin, "on_key"):
                plugin.on_key(self.key)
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
        self.bridge.geo_challenge.stop()
        for tab in list(self.opened):
            if tab != LOBBY:
                self.plugin.close_tab(tab)
                self._forget(tab, clear_unread=True)
        self.unread_chat.clear()
        self.selected = None
        self.selected_game = "tic-tac-toe"
        self.match_game = "any"
        self.selected_cq = None
        self.cq_feedback = ""
        self.action_hitboxes.clear()
        self.action_hover.clear()
        self.action_focus.clear()
        self.action_pressed.clear()
        self.sync_feedback.clear()
        for tab in list(self.replays):
            self._replay_stop(tab)
        self.replays.clear()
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

    def _library_catalog(self):
        """Discover standalone solo modes without advertising them over RF."""
        games = self._catalog()
        if getattr(self.bridge, "geo_challenge", None) is not None:
            return [GEO_LIBRARY_ENTRY, *games]
        return games

    def _library_game_info(self, key):
        return next((info for info in self._library_catalog() if info.key == key), None)

    @staticmethod
    def _library_game_mode(game):
        return "Solo · Globus · Offline" if game.key == GEO_LIBRARY_KEY else (
            "Play here" if game.key in NATIVE_GAMES else "Full app")

    def _sessions(self):
        return self._engine().sessions() if self._engine() else []

    def _session(self, sid):
        try:
            return self._engine().session(sid) if self._engine() else None
        except (KeyError, ValueError):
            return None

    @staticmethod
    def _cq_id(row):
        return "%s|%s" % (row["callsign"], row["game_id"])

    def _heard_cqs(self):
        engine = self._engine()
        if not engine:
            return []
        return engine.match_candidates(None if self.match_game == "any" else self.match_game,
                                       [g.key for g in self._catalog()])

    def _toggle_match_availability(self, enabled):
        engine = self._engine()
        if not engine:
            return
        try:
            engine.set_match_availability(enabled)
        except (ValueError, RuntimeError) as exc:
            return self._error(exc)
        self.changed()

    def _edit_reply_games(self):
        engine = self._engine()
        if not engine:
            return
        games = [g for g in self._catalog() if g.max_players >= 2 and 1 <= g.game_id <= 16]
        def apply(values):
            if values is None:
                return
            engine.set_match_preferences([g.key for g in games if values.get(g.key) is True])
            self.changed()
        self.plugin.ask("Games to answer CQs for",
                        fields=[ui.check_field(g.key, g.name, checked=g.key in engine.discovery_games)
                                for g in games],
                        text="Only answer calls for these games. Any-game CQs advertise your selected interests.",
                        ok="Save", cancel="Cancel", tab=LOBBY, on_answer=apply)

    def _match_mode(self):
        game = self._game_info(self.match_game)
        return ("Hands" if self._engine() and self._engine().transport.supports_hands
                and (game is None or 1 <= game.game_id <= 16) else "CQ broadcast")

    @staticmethod
    def _match_signal(row):
        snr = row.get("rx_snr")
        return row.get("source", "CQ") + (" · %+.1f dB" % snr if isinstance(snr, (int, float)) else "")

    def _selected_cq(self):
        requests = self._heard_cqs()
        if not requests:
            self.selected_cq = None
            return None
        options = {self._cq_id(row): row for row in requests}
        if self.selected_cq not in options:
            self.selected_cq = self._cq_id(requests[0])
        return options[self.selected_cq]

    def _open_game_library(self):
        self.library_page = 0
        self.lobby_view = "games"
        self._layout(LOBBY, self._lobby_layout())
        self.plugin.refresh(LOBBY)

    def _find_players(self):
        self.lobby_view = "match"
        self._layout(LOBBY, self._lobby_layout(), focus=True)
        self.plugin.refresh(LOBBY)

    def _call_cq(self, *, legacy=False):
        """Explicit broadcast request, never automatic on viewing the lobby."""
        if not self._engine():
            return
        key = self.match_game
        if key != "any" and self._game_info(key) is None:
            return self._error("The chosen game is no longer available")
        title = "any game" if key == "any" else self._game_info(key).name
        # Set the initial queue state *before* the transport can emit a more
        # specific rejection. Local acceptance does not mean RF transmission.
        self.cq_feedback = "CQ for %s requested · not yet on air." % title
        if self._perform(lambda: self._engine().call_cq(None if key == "any" else key, legacy=legacy)):
            self._layout(LOBBY, self._lobby_layout())
            self.plugin.refresh(LOBBY)
        else:
            self.cq_feedback = ""

    def _answer_cq(self, key=None):
        """One operator-confirmed invitation; picking a row sends no RF."""
        if key is not None:
            self.selected_cq = key
        row = self._selected_cq()
        if not row or (key is not None and self._cq_id(row) != key):
            return self._error("That player's CQ is no longer available")
        catalog = [game for game in self._catalog() if game.game_id in row["game_ids"]]
        if not catalog:
            return self._error("No installed games match this CQ")
        options = [ui.option(game.key, game.name) for game in catalog]
        key_default = self.selected_game if self.selected_game in {g.key for g in catalog} else catalog[0].key
        self.plugin.ask(
            "Invite %s to play" % row["callsign"],
            fields=[ui.choice_field("game", options, value=key_default,
                                    label="Game")],
            text="Send a directed game invitation to this station. "
                 "Nothing is sent until you confirm.",
            ok="Send invitation", cancel="Cancel", tab=LOBBY,
            on_answer=lambda values: self._answer_cq_confirm(row["callsign"], row["game_ids"], values),
        )

    def _answer_cq_confirm(self, peer, game_ids, values):
        if values is None:
            return
        game_key = values.get("game")
        info = self._game_info(game_key)
        if not info or info.game_id not in game_ids:
            return self._error("The selected game does not match the CQ")
        try:
            # The service rechecks the recent CQ, preventing stale invitations.
            sid = self._engine().answer_cq(peer, game_key)
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            return self._error(exc)
        self.selected = sid
        self.lobby_view = "tables"
        self.filter = "all"
        self.show_game(sid)
        self.changed(sid)

    def _attention_rank(self, row):
        """Put actionable tables ahead of passive history, without reshuffling peers."""
        status = row.get("status")
        if status == "invited" and row.get("coordinator") != self.plugin.call:
            return 0
        if (status == "active" and row.get("current_player") == self.plugin.call
                and not row.get("has_pending_action") and not row.get("pending_action")):
            return 1
        if status == "joining":
            return 2
        if status == "lobby" and row.get("invited"):
            return 3
        if status == "active":
            return 4
        if status == "lobby":
            return 5
        if status == "observing":
            return 6
        return 7

    def _matches_lobby_filter(self, row, category):
        """One source of truth for counter totals, list and native dropdown."""
        status = row.get("status")
        archived = bool(row.get("archived"))
        hidden = bool(row.get("hidden"))
        if category == "hidden":
            return hidden
        if hidden:
            return False
        if category == "history":
            return archived or status in ("finished", "cancelled")
        if archived:
            return False
        if category == "all":
            return True
        if category == "active":
            return status == "active"
        if category == "turn":
            return (status == "active" and
                    row.get("current_player") == self.plugin.call and
                    not row.get("has_pending_action") and
                    not row.get("pending_action"))
        if category == "waiting":
            return (status == "active" and
                    (row.get("current_player") != self.plugin.call or
                     bool(row.get("has_pending_action") or row.get("pending_action")))) or (
                        status == "joining" or
                        (status == "lobby" and bool(row.get("invited"))))
        if category == "invites":
            return status == "invited" and row.get("coordinator") != self.plugin.call
        return False

    def _category_rows(self, category):
        return sorted((r for r in self._sessions()
                       if self._matches_lobby_filter(r, category)),
                      key=self._attention_rank)

    def _visible_sessions(self):
        return self._category_rows(self.filter)

    def _select_lobby_filter(self, category):
        if category not in {value for value, _ in LOBBY_FILTERS}:
            return
        self.filter = category
        self.lobby_view = "tables"
        rows = self._visible_sessions()
        self.selected = rows[0]["id"] if rows else None
        self.action_focus.pop(LOBBY, None)
        self.action_pressed.pop(LOBBY, None)
        self._layout(LOBBY, self._lobby_layout())
        self.plugin.refresh(LOBBY)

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
        if tab == "arcade:live":
            if self._live_follower is not None:
                self._live_follower.close()
                self._live_follower=None
            self._live_auto_follow=False
            if self._live_timer is not None:
                self._live_timer.cancel()
                self._live_timer = None
            geo=getattr(self.bridge,"geo_challenge",None)
            if geo is not None:geo.stop_live_locations()
        if clear_unread and tab.startswith("game:"):
            self.unread_chat.pop(tab[5:], None)
        self.sent.pop(tab, None)
        self.drafts.pop(tab, None)
        self.hitboxes.pop(tab, None)
        self.wayfarer_drafts.pop(tab, None)
        self.home_hitboxes.pop(tab, None)
        self.action_hitboxes.pop(tab, None)
        self.action_hover.pop(tab, None)
        self.action_focus.pop(tab, None)
        self.action_pressed.pop(tab, None)
        self.sync_feedback.pop(tab, None)
        self._replay_stop(tab)
        self.replays.pop(tab, None)
        if tab == LOBBY:
            self.home_session_hitboxes = []
        self.panels.pop(tab, None)
        self.selected_move_revisions.pop(tab, None)
        self.dots_selected.pop(tab, None)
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

    def show_live_games(self):
        if not self.available() or not self._engine(): return False
        if "arcade:live" not in self.opened and len(self.opened) >= MAX_GAME_TABS+1:
            return self._error("Close another Arcade tab first")
        # Opening the player must work even when the optional HTTP feed is down.
        if self._live_follower is None:
            from .live_feed_hosts import ShowHosts
            try:self._live_follower=ShowHosts(self._engine())
            except (OSError,ValueError) as exc:self.plugin.log('Arcade Live feed unavailable:',exc)
        self._layout("arcade:live", self._live_layout(), focus=True)
        self.plugin.refresh("arcade:live")
        self._schedule_live()
        return True

    def _live_cue(self):
        """A stale/unreachable HTTP feed is not a new round announcement."""
        follower=self._live_follower
        if follower is None:return None
        status=getattr(follower,'status',None)
        if callable(status) and status():return None
        return follower.current()

    def _live_matching_cue(self):
        cue=self._live_cue()
        code=self._live_player.get('code','').replace('-','')[:4]
        if self._live_auto_follow and cue and cue.get('active') and code==cue.get('round_code'):
            return cue
        return None

    def _live_choices(self):
        p=self._live_player
        cue=self._live_matching_cue()
        values=cue.get('options',[]) if cue else (p['challenge'] or {}).get('choices',[])
        if p['game']=='qrp' and not values:values=['Check in']
        return [(letter,str(values[i]) if i<len(values) else 'Select '+letter)
                for i,letter in enumerate('ABCD'[:len(values)] if values else 'ABCD')]

    def _live_can_send(self):
        p=self._live_player;e=self._engine()
        if not e or not e.tx_enabled or e.observer_mode or not p['code']:return False
        cue=self._live_matching_cue()
        if self._live_auto_follow and not cue:return False
        if cue and cue.get('state')=='revealed':return False
        if cue and isinstance(cue.get('deadline'),(int,float)) and cue['deadline']<=time.time():return False
        if p['game']=='dx_checkin':
            from .live_dx import normalize_grid
            try:normalize_grid(p['grid'])
            except ValueError:return False
            return True
        return p['choice'] in dict(self._live_choices())

    def _schedule_live(self):
        if self._live_timer is None and "arcade:live" in self.opened and self.available():
            e=self._engine()
            if (e and e.live_games.snapshot()["active"]) or self._live_follower:
                self._live_timer=self.plugin.after(
                    .12 if e and e.live_games.snapshot()['active'] and
                    (self._live_motion.animating() or self._live_feed.current) else
                    1.0,self._live_tick)

    def _live_tick(self):
        self._live_timer=None
        if "arcade:live" not in self.opened or not self.available():return
        if self._live_auto_follow and self._live_follower:
            cue=self._live_cue()
            if cue and cue.get('active'):
                code=cue.get('extended_code') or cue.get('round_code')
                if code and code!=self._live_player['code']:
                    self._live_load_code(code,follow=True)
        self._layout("arcade:live",self._live_layout())
        self.plugin.refresh("arcade:live")
        self._schedule_live()

    def _live_layout(self):
        engine=self._engine()
        data=engine.live_games.snapshot() if engine else {"active":False,"round":None,"game":[],"all_time":[]}
        r=data["round"]
        player=self._live_player
        hosted=bool(data['active'])
        if hosted:
            tools=[ui.button('live-reveal','Reveal answer',enabled=bool(r and not r['revealed'])),
                   ui.button('live-next','Next round',enabled=bool(data.get('mode')=='manual' and r and r['revealed'])),
                   ui.button('live-end','End event'),ui.button('live-refresh','Refresh')]
        else:
            tools=[ui.button('live-submit','Enter code'),ui.button('live-feeds','Show source'),
                   ui.button('live-start','Host event')]
        side=[]
        bottom=[]
        cue=self._live_cue()
        if not hosted:
            from .live_feed_hosts import selected_stream_url
            source=getattr(self._live_follower,'label','Manual / offline')
            side.append(ui.label('SHOW · '+str(source)[:65]))
            stream_url=selected_stream_url(self._live_follower)
            if stream_url:side.append(ui.button('live-watch','Watch stream',tip=stream_url))
            if cue and cue.get('active'):
                side.append(ui.button('live-join','Following show ✓' if self._live_auto_follow else 'Join live show',
                                      enabled=not self._live_auto_follow))
                rx=cue.get('receiver') or {}
                if rx.get('name'):side.append(ui.label('RX · '+str(rx['name'])[:65]))
                if cue.get('band'):side.append(ui.label('BAND · '+str(cue['band'])))
                if 'checkins' in cue:side.append(ui.label(str(cue['checkins'])+' stations received'))
            elif self._live_follower and getattr(self._live_follower,'connected',False):
                side.append(ui.label('Waiting for show feed · manual codes work'))
            if not player['code']:
                bottom=[ui.label('Game code'),ui.entry('live-code',value=player['typing'],placeholder='Enter code shown on stream',max=9,live=True),
                        ui.button('live-load-code','Load game',enabled=bool(player['typing']))]
            side.append(ui.label('PLAYER · '+str(player['code'] or 'Not joined')))
            if player['code']:
                if player['game']=='barricade' and engine:
                    from .live_progression import team_for
                    side.append(ui.label('YOUR TEAM · '+str(team_for(engine.callsign) or 'Unassigned')))
                if player['game']=='dx_checkin':
                    side.append(ui.label('Your locator · '+(player['grid'] or 'Not set')))
                    bottom=[ui.label('Your locator'),ui.entry('live-grid',value=player['grid'],placeholder='CN85',max=4,live=True),
                            ui.button('live-transmit','Transmit check-in',enabled=self._live_can_send())]
                else:
                    from .live_dx_profile import remembered_grid
                    matching=self._live_matching_cue()
                    grid=remembered_grid(engine) if engine else ''
                    if grid and matching and matching.get('distance_scoring') and player['game'] not in ('game_vote','band_vote'):
                        side.append(ui.button('live-distance-opt-in',
                            ('Grid bonus ON · '+grid) if player.get('distance_opt_in') else ('Share '+grid+' for distance bonus')))
                    side.append(ui.choice('live-choice',[ui.option(ch,ch+' · '+label[:45])
                        for ch,label in self._live_choices()],value=player['choice'],tip='Selection is local only'))
                side.append(ui.button('live-transmit','Retry RF' if player.get('submitted') else 'Transmit check-in' if player['game']=='dx_checkin' else 'Transmit answer / vote',
                                      enabled=self._live_can_send()))
            previous=(cue or {}).get('previous_answer') or {}
            if previous.get('answer'):
                side.append(ui.label('PREVIOUS ANSWER'))
                side.append(ui.label(str(previous['answer'])[:150]))
            scores=(cue or {}).get('leaderboard') or []
            if scores:
                side.extend([ui.label('SHOW LEADERBOARD'),ui.table('live-show-scores',['Callsign','Points'],[
                    ui.cells(x['callsign'],x['callsign'],str(x.get('points',0))) for x in scores[:15]])])
        else:
            timing=data.get('timing') or {}
            if timing:
                from .live_presets import PRESETS
                pace=timing.get('preset');side.append(ui.label('PACE · '+(PRESETS[pace].label if pace in PRESETS else 'Custom')))
            if r:
                awards={x['callsign']:x['points'] for x in (data.get('last_result') or {}).get('awards',[]) if (data.get('last_result') or {}).get('code')==r['code']}
                side.extend([ui.label('RECEIVED · '+str(len(r['entries']))),ui.table('live-entries',['Callsign','Result'],[
                    ui.cells(x['callsign'],x['callsign'],('Voted' if r.get('voting') else '+'+str(awards.get(x['callsign'],0))+' pts') if r['revealed'] else 'Received') for x in r['entries']])])
            for key,title in (('game','EVENT SCORE'),('all_time','ALL TIME')):
                side.extend([ui.label(title),ui.table('live-'+key,['Callsign','Points'],[
                    ui.cells(x['callsign'],x['callsign'],str(x['points'])) for x in data[key]])])
        return {'title':'Arcade Live','toolbar':tools,'side':side,
                'status':'Host receives only · no RF acknowledgment' if hosted else 'Answers travel by RF · choosing and joining are local',
                'bottom':bottom,'canvas':ui.canvas(background=ARCADE['bg'])}

    def _live_load_code(self,code,*,follow=False):
        """All preparation happens in the Live tab, never by RF or a popup."""
        from .live_round_codes import split_code,code_hint
        from .live_extended import reconstruct
        from .live_dx_profile import remembered_grid
        player=self._live_player
        code=str(code or '').strip().upper()
        try:
            _short,descriptor=split_code(code)
            challenge=reconstruct(code) if descriptor is not None else None
            hint=code_hint(code)
        except ValueError as ex:
            player['status']='Invalid code: '+str(ex)[:100]
            self.changed()
            return False
        if code==player['code'] and follow==self._live_auto_follow:
            self.changed();return True
        self._live_auto_follow=follow
        player.update(code=code,typing=code,choice=None,challenge=challenge,
                      game=hint['game_key'],submitted=False,status='Choose an answer, then transmit')
        geo=getattr(self.bridge,'geo_challenge',None)
        if geo is not None:
            geo.stop_live_locations()
        if hint['game_key']=='geography' and geo is not None:
            if geo.open_live_locations(_short,
                lambda letter:self._live_control('live-choice',letter,'pick')):
                player['status']='Choose on Globus or the Arcade Live board · no automatic RF'
        if hint['game_key']=='dx_checkin':
            player['grid']=remembered_grid(self._engine())
            player['status']='Check your locator, then click Transmit check-in'
        self.changed()
        return True

    def _live_transmit(self):
        p=self._live_player
        e=self._engine()
        if not self._live_can_send():
            return
        if p['game']=='dx_checkin':
            from .live_dx import normalize_grid
            from .live_dx_profile import save_grid
            try:grid=normalize_grid(p['grid'])
            except ValueError as exc:
                p['status']=str(exc);self.changed();return
            def send():
                if p['remember']:save_grid(e,grid)
                e.submit_live_checkin(p['code'],grid)
            ok=self._perform(send)
        elif p['choice'] in 'ABCD' if p['choice'] else False:
            from .live_dx_profile import remembered_grid
            cue=self._live_matching_cue()
            grid=remembered_grid(e) if p.get('distance_opt_in') and cue and cue.get('distance_scoring') and p['game'] not in ('game_vote','band_vote') else None
            ok=self._perform(lambda:e.submit_live_answer(p['code'],p['choice'],grid=grid) if grid else e.submit_live_answer(p['code'],p['choice']))
        else:return
        if ok:
            p['submitted']=True
            p['status']='Submission requested · watch for your callsign on stream'
            self.changed()

    def _live_answer_prompt(self,code,selected='A',extra=None,challenge=None):
        from .live_round_codes import code_hint
        hint=code_hint(code)
        title=hint['title'] if hint else 'Legacy / unrecognized game'
        activity=hint['activity'] if hint else 'answer'
        if selected not in 'ABCD':return
        engine=self._engine()
        if not engine:return
        if challenge is None:
            from .live_extended import reconstruct
            try:challenge=reconstruct(code)
            except ValueError:challenge=None
        options=[ui.option(letter,letter+'. '+str(item)) for letter,item in
                 zip('ABCD',challenge['choices'])] if challenge else [ui.option(x,x) for x in 'ABCD']
        text=extra or 'Read the clue and four choices on the stream or from the net controller. The host validates the round. No automatic transmit.'
        if challenge:
            text=str(challenge['prompt'])+'\n'+text
        def transmit(values):
            if values is not None:
                self._perform(lambda:engine.submit_live_answer(code,values['answer']))
        self.plugin.ask(title+' · '+code,
            fields=[ui.choice_field('answer',options,
                   label='Your '+('vote' if activity=='vote' else 'answer'),value=selected)],
            text=text,
            ok='Transmit '+('vote' if activity=='vote' else 'answer'),
            cancel='Cancel',tab='arcade:live',on_answer=transmit)

    def _live_feed_sources(self):
        """Pick a persistent host, or save/edit/delete one without touching RF."""
        hosts=self._live_follower
        if hosts is None:
            from .live_feed_hosts import ShowHosts
            e=self._engine()
            if not e:return
            hosts=ShowHosts(e)
            self._live_follower=hosts
        if not hasattr(hosts,'choices'):
            return self._error('This feed source is managed outside the client')
        choose=[ui.option(key or '@manual',label) for key,label in hosts.choices()]
        choose.extend([ui.option('@add','Add a new show host'),
                       ui.option('@edit','Edit a saved host'),
                       ui.option('@remove','Remove a saved host')])
        def picked(result):
            if result is None:return
            target=result.get('source')
            if target=='@add':self._live_edit_feed()
            elif target=='@edit':self._live_choose_edit_feed()
            elif target=='@remove':self._live_choose_remove_feed()
            else:
                if self._perform(lambda:hosts.set_selected('' if target=='@manual' else target)):
                    self._live_auto_follow=False
                    self.changed();self._schedule_live()
        self.plugin.ask('Arcade Live · Show source',fields=[
            ui.choice_field('source',choose,value=hosts.selected or '@manual',label='Follow a show')],
            text='The selected feed supplies questions and scores only. Manual codes still work for games on any host. Switching does not transmit RF.',
            ok='Use / manage source',cancel='Cancel',tab='arcade:live',on_answer=picked)

    def _live_edit_feed(self,original=None):
        hosts=self._live_follower
        if hosts is None or not hasattr(hosts,'save_profile'):return
        profile=hosts.profiles.get(original,{}) if original else {}
        def save(values):
            if values is None:return
            def update():
                hosts.save_profile(values.get('name',''),values.get('url',''),
                    values.get('header',''),values.get('secret',''),
                    original=original,keep_secret=bool(original and not values.get('secret')))
            if self._perform(update):
                self._live_auto_follow=False
                self.changed();self._schedule_live()
        self.plugin.ask('Save Arcade Live feed',fields=[
            ui.text_field('name',label='Host name',value=profile.get('name',''),max=48),
            ui.text_field('url',label='Feed URL (https://... or http://localhost)',
                          value=profile.get('url',''),max=512),
            ui.text_field('header',label='NetBird header name (optional)',
                          value=profile.get('header_name',''),max=80),
            ui.text_field('secret',label='Header secret (optional; blank keeps saved one)',max=200)],
            text='Ragtime currently displays typed fields as ordinary text, including the secret field. Use this only on your private screen; saved secrets are never redisplayed. Settings are stored locally with owner-only permissions. HTTPS is required when using authentication. No RF is sent.',
            ok='Save and follow',cancel='Cancel',tab='arcade:live',on_answer=save)

    def _live_choose_edit_feed(self):
        hosts=self._live_follower
        if not hosts or not hosts.profiles:return self._error('No saved feed hosts to edit')
        def chosen(values):
            if values is not None:self._live_edit_feed(values.get('host'))
        self.plugin.ask('Edit show host',fields=[
            ui.choice_field('host',[ui.option(name,name) for name in hosts.profiles],
                            label='Saved host')],
            ok='Edit',cancel='Cancel',tab='arcade:live',on_answer=chosen)

    def _live_choose_remove_feed(self):
        hosts=self._live_follower
        if not hosts or not hosts.profiles:return self._error('No saved feed hosts to remove')
        def chosen(values):
            if values is None:return
            name=values.get('host')
            def delete(confirmed):
                if confirmed is not None and confirmed.get('yes')=='yes':
                    self._perform(lambda:hosts.remove_profile(name))
            self.plugin.ask('Remove '+str(name)+'?',fields=[ui.choice_field('yes',[
                ui.option('no','Keep host'),ui.option('yes','Remove host and credential')],
                label='Confirm removal',value='no')],
                text='This removes the saved feed and its private header credential. Manual game-code entry still works.',
                ok='Confirm',cancel='Cancel',tab='arcade:live',on_answer=delete)
        self.plugin.ask('Remove show host',fields=[
            ui.choice_field('host',[ui.option(name,name) for name in hosts.profiles],
                            label='Saved host')],
            ok='Select',cancel='Cancel',tab='arcade:live',on_answer=chosen)

    def _live_control(self,control,value=None,what=None):
        e=self._engine()
        if not e:return
        def start(values):
            if values is not None:
                from .live_presets import DEFAULT_PRESET
                def optional_int(name):
                    raw=str(values.get(name) or '').strip()
                    return int(raw) if raw else None
                def launch():
                    e.live_games.start(optional_int('minutes'),mode=values['mode'],
                        game=values['game'],preset=values.get('preset') or DEFAULT_PRESET,
                        vote_minutes=optional_int('vote_minutes'),
                        reveal_seconds=optional_int('reveal_seconds'),
                        duration_minutes=optional_int('duration'),
                        bands=[x.strip() for x in str(values.get('bands') or '').split(',') if x.strip()])
                self._perform(launch)
        if control=='live-code':
            self._live_player['typing']=str(value or '').strip().upper()[:9]
            if what=='done':self._live_load_code(self._live_player['typing'])
            else:self.changed()
        elif control=='live-load-code':
            self._live_load_code(self._live_player['typing'])
        elif control=='live-distance-opt-in':
            p=self._live_player
            p['distance_opt_in']=not p.get('distance_opt_in',False)
            self.changed()
        elif control=='live-choice':
            if self._live_player['code'] and isinstance(value,str) and value in dict(self._live_choices()):
                self._live_player['choice']=value
                self._live_player['status']=value+' selected locally · click Transmit to send'
                self.changed()
        elif control=='live-grid':
            self._live_player['grid']=str(value or '').strip().upper()[:4]
            self._live_player['remember']=False
            self.changed()
        elif control=='live-edit-grid':
            p=self._live_player
            code=p['code']
            from .live_dx import normalize_grid
            def set_grid(values):
                if values is None or p['code']!=code:return
                try:p['grid']=normalize_grid(values.get('grid',''))
                except ValueError as exc:p['status']=str(exc);self.changed();return
                p['remember']=values.get('remember')=='yes'
                p['status']='Grid ready · transmit when ready';self.changed()
            self.plugin.ask('DX Challenge · Your grid',fields=[
                ui.text_field('grid',label='Four-character Maidenhead grid',value=p['grid'],max=4),
                ui.choice_field('remember',[ui.option('yes','Remember locally'),ui.option('no','This round only')],value='yes' if p['remember'] else 'no')],
                text='Only the approximate four-character grid is sent with your explicit RF check-in.',ok='Use grid',cancel='Cancel',tab='arcade:live',on_answer=set_grid)
        elif control=='live-remember-grid':
            self._live_player['remember']=bool(value)
            self.changed()
        elif control=='live-transmit':
            self._live_transmit()
        elif control=='live-feeds':
            self._live_feed_sources()
        elif control=="live-start":
            from .live_games import GAMES
            from .live_presets import preset_options,DEFAULT_PRESET
            self.plugin.ask("Host Arcade Live",fields=[
                ui.choice_field("mode",[ui.option("fixed","Scheduled game"),ui.option("party","Automated party"),ui.option("manual","Net controller")],label="Mode",value="party"),
                ui.choice_field("game",[ui.option(k,v[0]) for k,v in GAMES.items()],label="First game",value="trivia"),
                ui.choice_field("preset",[ui.option(k,label) for k,label in preset_options()]+[
                    ui.option('custom','Custom / legacy 60m / 10m / 90s')],label="Timing preset",value=DEFAULT_PRESET),
                ui.text_field("minutes",label="Round minutes override (blank = preset)",value="",max=4),
                ui.text_field("vote_minutes",label="Vote minutes override (blank = preset)",value="",max=4),
                ui.text_field("reveal_seconds",label="Reveal seconds override (blank = preset)",value="",max=4),
                ui.text_field("duration",label="Total event minutes (blank = ongoing)",value="",max=5),
                ui.text_field("bands",label="Available bands (comma separated, optional)",value="",max=60)],
                text="Local: 3m answers / 1m vote. Regional: 30m answers / 8m vote. Global: each answer stays open 24 hours, not a 24-hour event cap. All values editable. SDR rotation remains external; host does not transmit.",
                ok="Start hosting",cancel="Cancel",tab="arcade:live",on_answer=start)
        elif control=='live-watch':
            import webbrowser
            from .live_feed_hosts import selected_stream_url
            url=selected_stream_url(self._live_follower)
            if url:
                try:opened=webbrowser.open(url)
                except (OSError,webbrowser.Error):opened=False
                if not opened:self.plugin.tell('Open this stream in your browser: '+url,title='Watch Live')
        elif control=='live-join':
            cue=self._live_cue()
            if cue and cue.get('active'):
                self._live_load_code(cue.get('extended_code') or cue.get('round_code'),follow=True)
        elif control=="live-submit":
            def load_manual(values):
                if values is not None:
                    code=str(values.get('code') or '').strip().upper()
                    self._live_player['typing']=code
                    self._live_load_code(code)
            self.plugin.ask('Enter game code',fields=[
                ui.text_field('code',label='4 or 8 hexadecimal characters',
                              value=self._live_player['typing'],max=9)],
                text='Works without a show feed. Loading a code does not transmit.',
                ok='Load game',cancel='Cancel',tab='arcade:live',on_answer=load_manual)
        elif control=="live-reveal":self._perform(e.live_games.reveal)
        elif control=="live-next":
            from .live_games import GAMES
            def advance(values):
                if values is not None:self._perform(lambda:e.live_games.next_round(values["game"],values.get("band") or None))
            fields=[ui.choice_field("game",[ui.option(k,v[0]) for k,v in GAMES.items()],label="Next game",value="trivia")]
            bands=e.live_games.snapshot().get("bands",[])
            if bands:fields.append(ui.choice_field("band",[ui.option(b,b) for b in bands],label="Band",value=e.live_games.snapshot()["band"]))
            self.plugin.ask("Next round",fields=fields,ok="Open round",cancel="Cancel",tab="arcade:live",on_answer=advance)
        elif control=="live-end":self._perform(e.live_games.end)
        elif control=="live-refresh":self.changed()

    def _paint_live_player(self,canvas):
        import textwrap
        p=self._live_player;cue=self._live_cue();matching=self._live_matching_cue()
        w=canvas.width;h=canvas.height;pad=24 if w>=500 else 12
        width=max(1,w-2*pad)
        def text(x,y,value,size=15,color=None,bold=False):
            canvas.font(size,bold=bold);canvas.text_colour(color or ARCADE['text']);canvas.text(x,y,value)
        def card(y,height,accent=None):
            canvas.pen(accent or ARCADE['line'],1);canvas.brush(ARCADE['raised']);canvas.rect(pad,y,width,height,9)
        def button(action,label,y,primary=True):
            self._canvas_button(canvas,'arcade:live',action,label,pad,y,width,46,
                                variant='primary' if primary else 'secondary')
        y=83
        if not p['code']:
            live=bool(cue and cue.get('active'))
            card(y,128,ARCADE['mint'] if live else None)
            text(pad+14,y+12,'●  ON AIR' if live else 'PLAY OVER THE RADIO',13,ARCADE['mint'],True)
            text(pad+14,y+39,_arcade_fit(str(cue.get('title') or 'Arcade Live') if live else 'Join the game show',width-28,22,bold=True),22,bold=True)
            text(pad+14,y+76,'Round '+str(cue.get('round_code','')) if live else 'Watch the show or use any announced code.',14,ARCADE['muted'])
            y+=142
            if live:button('live-join','JOIN LIVE SHOW  ›',y);y+=56
            button('live-submit','ENTER GAME CODE',y,not live);y+=58
            return
        title=(matching or {}).get('title') or (p['challenge'] or {}).get('title') or p['game'].replace('_',' ').title()
        card(y,72)
        text(pad+12,y+10,'FOLLOWING LIVE  ·  '+str(p['code']) if matching else 'MANUAL ROUND  ·  '+str(p['code']),13,ARCADE['mint'],True)
        text(pad+12,y+32,_arcade_fit(str(title),width-24,18,bold=True),18,bold=True)
        if matching and isinstance(matching.get('deadline'),(int,float)):
            from .live_presentation import countdown
            _,clock=countdown({'transition_at':matching['deadline'],'phase':matching.get('phase')},time.time())
            canvas.font(13,bold=True);canvas.text_colour(ARCADE['amber'])
            canvas.text(w-pad-12,y+10,clock,anchor='ne')
        y+=84
        prompt=(matching or {}).get('prompt') or (p['challenge'] or {}).get('prompt') or ('Enter your approximate grid to check in.' if p['game']=='dx_checkin' else 'Choose the announced answer.')
        lines=textwrap.wrap(str(prompt),width=max(16,width//10)) or ['']
        for line in lines[:4]:text(pad,y,line,16,bold=True);y+=21
        y+=10
        if p['game']=='dx_checkin':
            button('live-edit-grid','YOUR GRID  ·  '+(p['grid'] or 'SET LOCATOR'),y,False);y+=56
        else:
            choices=self._live_choices()
            # Use a single column on narrow canvases, preserving full labels.
            for letter,label in choices:
                if y+35>h-100:break
                label=letter+'   '+label
                self._canvas_button(canvas,'arcade:live','live-pick:'+letter,label,pad,y,width,38,
                                   variant='primary' if p['choice']==letter else 'secondary')
                y+=44
        if self._live_can_send():
            label='RETRY RF SUBMISSION' if p.get('submitted') else 'TRANSMIT CHECK-IN' if p['game']=='dx_checkin' else 'TRANSMIT '+str(p['choice'] or '')
            button('live-send',label,y);y+=53
        elif matching and matching.get('state')=='revealed':
            previous=matching.get('previous_answer') or {}
            award=next((x for x in previous.get('awards',[]) if x.get('callsign')==self._engine().callsign),None)
            message='ROUND REVEALED · waiting for next game'
            if previous.get('code')==matching.get('round_code') and award:
                message='ROUND RESULT · +'+str(award.get('points',0))+' POINTS'
            text(pad,y,_arcade_fit(message,width,14,bold=True),14,ARCADE['amber'],True);y+=28
        else:
            label='Feed unavailable · enter a manual code to play' if self._live_auto_follow and not matching else 'Select an answer / grid to enable transmit'
            text(pad,y,_arcade_fit(label,width,13),13,ARCADE['muted']);y+=26
        if y+22<=h:text(pad,y,_arcade_fit(p['status'],width,13),13,ARCADE['muted'])

    def _paint_live(self,canvas):
        import textwrap
        from .live_presentation import countdown
        e=self._engine()
        data=e.live_games.snapshot() if e else {"round":None,"active":False}
        r=data["round"]
        w=canvas.width
        self._live_motion.update(data)
        notice=self._live_feed.update(data)
        canvas.font(24,bold=True);canvas.text_colour(ARCADE["mint"]);canvas.text(24,16,"RADIO ARCADE LIVE")
        canvas.font(13);canvas.text_colour(ARCADE["muted"]);canvas.text(24,52,((r["title"] if data.get("active") and r else "PLAY · WATCH · COMPETE")+" · "+str(data.get("mode") or "ready")+((" · "+data["band"]) if data.get("band") else "")).upper())
        if not data.get('active'):
            self._paint_live_player(canvas)
            return
        label,timer=countdown(data)
        canvas.pen(ARCADE["line"],1);canvas.brush(ARCADE["raised"]);canvas.rect(24,78,max(1,w-48),77,8)
        canvas.font(12,bold=True);canvas.text_colour(ARCADE["muted"]);canvas.text(36,87,label)
        canvas.font(32,bold=True);canvas.text_colour(ARCADE["amber"]);canvas.text(36,107,timer)
        canvas.font(13,bold=True);canvas.text_colour(ARCADE["text"]);canvas.text(w-36,120,r["code"],anchor="ne")
        y=169
        if notice:
            canvas.pen(ARCADE["mint"],1+round(3*self._live_feed.emphasis()));canvas.brush("#145345");canvas.rect(24,y,max(1,w-48),48,7)
            canvas.font(16,bold=True);canvas.text_colour(ARCADE["mint"]);canvas.text(36,y+5,notice["callsign"]+" · "+notice["title"].upper())
            canvas.font(12);canvas.text_colour(ARCADE["text"]);canvas.text(36,y+27,notice["detail"][:max(10,(w-64)//7)])
            y+=58
        canvas.font(20,bold=True);canvas.text_colour(ARCADE["text"])
        for line in textwrap.wrap(r["question"],width=max(14,(w-48)//12)):
            canvas.text(24,y,line);y+=27
        y+=8
        ballot=data.get("ballot")
        bars=self._live_motion.values()
        for i,choice in enumerate(r["choices"]):
            correct=r["revealed"] and i in r.get("winners",[])
            lead=bool(ballot and i in ballot["leaders"] and not r["revealed"])
            pulse=bool(ballot and self._live_motion.pulse(i))
            label=choice
            if ballot:
                label+=f" · {ballot['counts'][i]} votes"+(" · LEADING" if lead else "")+(" · NEW VOTE" if pulse else "")
            elif r["revealed"]:label+=" · "+str(r["counts"][i])+" answers"
            lines=textwrap.wrap(label,width=max(12,(w-100)//9)) or [""]
            height=max(38,len(lines)*20+12)+(9 if ballot else 0)
            canvas.pen(ARCADE["mint"] if correct or lead or pulse else ARCADE["line"],2 if pulse else 1)
            canvas.brush("#145345" if correct else ARCADE["raised"])
            canvas.rect(24,y,max(1,w-48),height,5)
            canvas.font(16,bold=True);canvas.text_colour(ARCADE["mint"] if correct or lead else ARCADE["text"])
            canvas.text(36,y+5,chr(65+i)+(" ✓" if correct else ""))
            canvas.font(14)
            for j,line in enumerate(lines):canvas.text(70,y+5+j*20,line)
            if ballot and i<len(bars):
                canvas.pen(ARCADE["line"],1);canvas.brush(ARCADE["bg"]);canvas.rect(36,y+height-9,max(1,w-72),5)
                if bars[i]>0:
                    canvas.pen(ARCADE["mint"] if lead or correct else ARCADE["amber"],1);canvas.brush(ARCADE["mint"] if lead or correct else ARCADE["amber"])
                    canvas.rect(36,y+height-9,max(1,(w-72)*bars[i]),5)
            y+=height+6
        canvas.font(13);canvas.text_colour(ARCADE["muted"])
        canvas.text(24,y+4,str(len(r["entries"]))+" stations submitted · "+("Vote decided" if ballot and r["revealed"] else "Live vote totals" if ballot else "Results revealed" if r["revealed"] else "Answers hidden until reveal"))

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

    def show_watch(self, sid, focus=True):
        """Open a local receive-only spectator tab, never a player table."""
        monitor = getattr(self.bridge, "spectators", None)
        if not self.available() or not monitor:
            return False
        row = monitor.session(sid)
        if not row:
            return False
        tab = "watch:" + row["id"]
        if tab not in self.opened and len(self.opened) >= MAX_GAME_TABS + 1:
            self._error("Ragtime allows eight Arcade tabs. Close another first.")
            return False
        self._layout(tab, self._watch_layout(row), focus=focus)
        self.plugin.refresh(tab)
        return True

    def _watch_layout(self, row):
        view = row.get("view") or {}
        phase = view.get("phase") or row.get("status")
        invitee = row.get("invitee") or "another station"
        side = [
            ui.label("SPECTATOR · READ ONLY"),
            ui.label("You were not invited to play. Watching does not join the game or transmit."),
            ui.label("%s invited %s" % (row["coordinator"], invitee)),
            ui.label("Match #" + row["id"][-4:].upper()),
            ui.label("State: %s · revision %s" % (phase, row.get("revision", 0))),
        ]
        if not view:
            side.append(ui.label(
                "The invitation was cancelled." if row["status"] == "cancelled"
                else "Waiting for an overheard START or SNAPSHOT. No automatic sync request will be sent."))
        else:
            players = row.get("players") or []
            side.append(ui.label("PLAYERS"))
            side.append(ui.table(
                "watch-players", ["Station", "Turn"],
                [ui.cells(call, call, "▶" if call == row.get("current_player") else "")
                 for call in players]))
            last = row.get("last_move")
            if last:
                side.append(ui.label("LAST CONFIRMED MOVE"))
                side.append(ui.label("%s · %s" % (
                    last.get("actor", ""), last.get("description", ""))))
        if row.get("error"):
            side.append(ui.label("Recovery needed: " + str(row["error"])[:120]))
        return {
            "title": ("Watch · %s #%s" % (row["game"], row["id"][-4:]))[:68],
            "toolbar": [ui.button("lobby", "← Arcade"),
                        ui.stretch(), ui.label("READ ONLY")],
            "side": side, "bottom": [],
            "status": "SPECTATOR · READ ONLY · NO RADIO TRANSMISSIONS",
            "canvas": ui.canvas(background=ARCADE["bg"], hover=False, keys=False),
        }

    def watch_changed(self, sid=None):
        if not self.available():
            return
        monitor = getattr(self.bridge, "spectators", None)
        if not monitor:
            return
        for tab in tuple(self.opened):
            if not tab.startswith("watch:") or (sid and tab[6:] != str(sid).upper()):
                continue
            row = monitor.session(tab[6:])
            if row is None:
                self.plugin.close_tab(tab)
                self._forget(tab)
            else:
                self._layout(tab, self._watch_layout(row))
                self.plugin.refresh(tab)

    def gossip_started(self):
        """Countdown updates only while armed; no permanent UI polling."""
        self.changed()
        if self._gossip_tick_timer is None:
            self._gossip_tick_timer=self.plugin.after(5.0,self._gossip_tick)

    def _gossip_tick(self):
        self._gossip_tick_timer=None
        engine=self._engine()
        if not self.available() or engine is None:
            return
        self.changed()
        if engine.score_gossip_status()["status"]=="countdown":
            self._gossip_tick_timer=self.plugin.after(5.0,self._gossip_tick)

    def changed(self, sid=None, name=None, data=None):
        """Called on the plugin thread, never on ArcadeService's worker thread."""
        if not self.available():
            return
        from .cq_status import cq_status
        feedback = cq_status(name, data)
        if feedback is not None:
            self.cq_feedback = feedback
        if LOBBY in self.opened:
            self._layout(LOBBY, self._lobby_layout())
            self.plugin.refresh(LOBBY)
        if "arcade:live" in self.opened:
            self._layout("arcade:live", self._live_layout())
            self.plugin.refresh("arcade:live")
            self._schedule_live()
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
            if row.get("error") and any(word in row["error"].lower() for word in ("missed moves","state conflict","unconfirmed")):
                return row["error"]
            if row.get("has_pending_action") or row.get("pending_action"):
                return "Move pending · awaiting confirmation"
            next_call = row.get("current_player")
            if next_call:
                return (
                    "Your move"
                    if next_call == self.plugin.call
                    else "Waiting for " + next_call
                )
        if status == "invited":
            return "Invitation from " + str(row.get("coordinator") or "another station")
        if status == "lobby":
            invited = row.get("invited", [])
            if invited:
                return "Waiting for " + ", ".join(invited[:2]) + " to accept"
            return "Waiting for players"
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

    @staticmethod
    def _match_number(row):
        """A short, stable identifier users can match between cards and tabs."""
        return str(row.get("id", ""))[-4:].upper()

    def _friendly_game(self, row):
        info = self._game_info(row.get("game"))
        return info.name if info else str(row.get("game") or "Game")

    def _short_status(self, row):
        status = row.get("status", "")
        if status == "active":
            return (
                "YOUR TURN"
                if row.get("current_player") == self.plugin.call
                else "WAITING"
            )
        if status == "lobby" and row.get("invited"):
            return "INVITE SENT"
        return {
            "invited": "ACCEPT INVITE",
            "joining": "JOINING",
            "lobby": "SETTING UP",
            "finished": "FINISHED",
            "cancelled": "CANCELLED",
            "observing": "OBSERVING",
        }.get(status, status.upper()[:16])

    def _lobby_layout(self):
        engine = self._engine()
        sessions = self._visible_sessions()
        ids = {row["id"] for row in sessions}
        if self.selected not in ids:
            # Surface a newly arrived invitation or turn, but leave ordinary
            # table selection to the operator.
            urgent = next((r for r in sessions if self._attention_rank(r) <= 1), None)
            self.selected = (sessions[0]["id"] if sessions and self.filter != "all"
                             else urgent["id"] if urgent else None)
        catalog = self._catalog()  # RF/CQ games only.
        library_catalog = self._library_catalog()  # Also includes local-only solo modes.
        if self.selected_game not in {g.key for g in library_catalog} and library_catalog:
            self.selected_game = library_catalog[0].key
        selected = next((s for s in sessions if s["id"] == self.selected), None)
        selected_game = self._library_game_info(self.selected_game)
        counters = {category: len(self._category_rows(category))
                    for category, _, _ in LOBBY_METRICS}

        toolbar = [
            ui.menu(
                "actions", "Actions",
                [
                    ui.item("new", "New game…"),
                    ui.item("find", "Find players (CQ)…"),
                    ui.item("games", "Game library"),
                    ui.item("scores", "Heard high scores"),
                    ui.item("live-games", "Arcade Live · Play"),
                    ui.item("geo-launch", "Globus Geography · Solo offline"),
                    ui.item("hidden", "Tables set aside"),
                    ui.item("refresh", "Refresh tables"),
                    ui.separator(),
                    ui.item("full", "Open full Radio Arcade"),
                    ui.item("web", "Open Radio Arcade in browser"),
                ],
                tip="Game and table actions; anchored at the left of the toolbar",
            ),
            ui.choice(
                "filter",
                [ui.option(value, label) for value, label in LOBBY_FILTERS],
                value=self.filter,
                tip="Filter your local game tables",
            ),
            ui.stretch(),
        ]
        side = [
            ui.choice(
                "lobby-view",
                [ui.option(value, label) for value, label in LOBBY_VIEWS],
                value=self.lobby_view,
            )
        ]
        from .airtime_status import airtime_status
        side.append(ui.label(airtime_status(self.plugin.transport)))
        if self.send_feedback:
            side.append(ui.label("RADIO · " + self.send_feedback))
        if self.lobby_view == "scores":
            from .solo_scoreboard import solo_challenge_lines
            solo = engine.arcade_solo_challenges() if engine else []
            side += [ui.label("SOLO CHALLENGES · YOUR BEST VS BEST HEARD"),
                     ui.button("geo-launch", "🌐 Play Globus Geography",
                               tip="10 locations per run · click Globus · no RF"),
                     ui.button("world-score-share", "🌍 Report bests to DX Cluster website",
                               tip="Manual internet upload · preserve original callsigns · no RF"),
                     ui.label("HEARD CALLSIGNS ARE UNVERIFIED CLAIMS")]
            for challenge in solo:
                game_id = challenge["game_id"]
                name = ("Globus Geography" if game_id == 19 else
                        next((g.name for g in engine.catalog()
                              if g.game_id == game_id), f"Game #{game_id}"))
                side.append(ui.label(name.upper()))
                for line in solo_challenge_lines(challenge):
                    side.extend(ui.label(block) for block in
                                _native_wrapped_blocks(line,width=29))
        elif self.lobby_view == "match":
            heard = self._heard_cqs()
            chosen = self._selected_cq()
            current = next((g.name for g in catalog if g.key == self.match_game),
                           "Any game")
            cq_game_options = [ui.item("any", "Any game")] + [
                ui.item(g.key, g.name) for g in catalog]
            side += [
                ui.label("FIND PLAYERS · " + self._match_mode().upper()),
                ui.menu("match-scope", "Game: " + current, cq_game_options),
                ui.button("match-reply-games", "Answer CQs for… (%d games)" % len(engine.discovery_games) if engine else "Answer CQs for…"),
                ui.button("match-availability", "Stop answering CQs" if engine and engine.discovery_auto_reply
                          else "Available to play · answer CQs",
                          enabled=bool(engine and engine.transport.supports_hands)),
                ui.button("call-cq", "Call CQ · compact"),
                ui.button("legacy-cq", "Legacy CQ · older Radio Arcade clients"),
                ui.check("legacy-game-wire", "Legacy game packets · older Radio Arcade clients",
                         checked=self.bridge.legacy_game_wire,
                         tip="Full v6 envelopes for older plugins; compact saves substantial airtime on slow FSK."),
                ui.label(self.cq_feedback or "No request transmitted by opening this view."),
                ui.label("PLAYERS · %s" % len(heard)),
                ui.button("answer-cq", "Invite selected station",
                          enabled=chosen is not None),
                                ui.table("heard-cqs", ["Station", "Game", "Heard via"], [
                    ui.cells(self._cq_id(row), row["callsign"], row["game"], self._match_signal(row))
                    for row in heard
                ], value=self.selected_cq),
            ]
        elif self.lobby_view == "games":
            game_rows = [
                ui.cells(
                    g.key,
                    g.name,
                    "Solo" if g.key == GEO_LIBRARY_KEY else
                    "%d–%d" % (g.min_players, g.max_players),
                    self._library_game_mode(g),
                )
                for g in library_catalog
            ]
            side += [
                ui.label("GAME LIBRARY · %d GAMES" % len(library_catalog)),
                ui.choice(
                    "game-picker",
                    [ui.option(g.key, g.name) for g in library_catalog],
                    value=self.selected_game,
                    tip="Choose a radio game or a local solo game; selecting does not transmit",
                ),
                ui.button(
                    "invite-game",
                    ("🌐 Play solo · Globus Geography" if self.selected_game == GEO_LIBRARY_KEY
                     else "Start / invite · %s" % (selected_game.name if selected_game else "game")),
                    enabled=selected_game is not None,
                ),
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
            ]
        else:
            session_rows = []
            for row in sessions[:500]:
                session_rows.append(
                    ui.cells(
                        row["id"],
                        "%s · %s #%s"
                        % (
                            self._short_status(row),
                            self._friendly_game(row),
                            self._match_number(row),
                        ),
                    )
                )
            side += [
                ui.label("YOUR TABLES"),
                ui.table(
                    "sessions",
                    ["GAME TABLE · STATUS"],
                    session_rows,
                    value=self.selected,
                ),
                ui.label(
                    self._session_summary(selected)
                    if selected
                    else (
                        (
                            "No games yet. Choose a game card to invite a friend over "
                            "Ragtime, or use New game above."
                            if self.filter == "all"
                            else "No tables need attention in this view."
                        )
                        if not sessions
                        else "Select a table for details, or double-click to play."
                    )
                ),
            ]
            if selected:
                table_items = [ui.item("open", "Open table")]
                if selected.get("hidden"):
                    table_items.append(ui.item("unhide", "Return to my tables"))
                else:
                    table_items.append(ui.item("hide", "Set aside locally"))
                if (selected["status"] == "invited"
                        and selected.get("coordinator") != self.plugin.call):
                    table_items.append(ui.item("accept", "Accept invitation"))
                if (selected["status"] in ("finished", "cancelled")
                        and not selected.get("archived")):
                    table_items.append(ui.item("archive", "Archive locally"))
                if selected.get("archived"):
                    table_items.append(ui.item("restore", "Restore to tables"))
                side.append(ui.menu("table-actions", "Table actions", table_items))
        gossip=engine.score_gossip_status() if engine else {"status":"idle"}
        if gossip["status"]=="countdown":
            toolbar.insert(1,ui.button("cancel-score-gossip",
                                       "Cancel gossip (%ds)"%gossip["seconds_remaining"]))
        return {
            "title": "Radio Arcade",
            "toolbar": toolbar,
            "side": side,
            "status": (
                "%s · %d in play · %d your turn · %d waiting · %d invites · %d history"
                % ((self.plugin.call or "No callsign"),
                   counters["active"], counters["turn"], counters["waiting"],
                   counters["invites"], counters["history"])
            ),
            "canvas": ui.canvas(background=ARCADE["bg"], hover=True, keys=True),
        }

    def _session_summary(self, row):
        if not row:
            return ""
        peers = ", ".join(self._other_stations(row)) or "No other stations yet"
        return "%s · Match %s\nWith %s\n%s" % (
            self._friendly_game(row),
            self._match_number(row),
            peers,
            self._status(row),
        )

    def _create(self, game_key=None):
        if game_key == GEO_LIBRARY_KEY:
            # Same local entry point as the Scores shortcut. Never create a
            # hosted table, ask for a callsign, or queue a radio packet.
            self.bridge.geo_challenge.open()
            return
        if not self._engine():
            return
        catalog = self._catalog()
        if not catalog:
            return self._error("No games are currently available")
        if game_key is None:
            # The game selector is a native dropdown in the library tab,
            # never a form with a radio button for every installed game.
            self._open_game_library()
            return
        key = game_key if game_key in {g.key for g in catalog} else self.selected_game
        info = self._game_info(key)
        can_solo = bool(info and info.min_players == 1)
        fields = [
            ui.text_field(
                "peer",
                "Friend's callsign (optional for solo)"
                if can_solo else "Friend's callsign",
                max=10,
            )
        ]
        if key=="world-conquest":
            fields.append(ui.choice_field("world_rules",[
                ui.option("quick","Quick Conquest · original"),
                ui.option("classic","Classic seeded Risk")],
                value="quick",label="World Conquest rules"))
        if key == "poker" or (game_key is None and info and info.key == "poker"):
            fields += [
                ui.choice_field("poker_variant",[ui.option("draw","Five-card Draw"),
                                                ui.option("holdem","Texas Hold'em"),
                                                ui.option("omaha","Omaha")],value="draw",label="Poker variant"),
                ui.choice_field("poker_hands",[ui.option("5","5 hands"),ui.option("10","10 hands"),
                                              ui.option("0","Unlimited"),ui.option("1","Quick hand · Draw only")],
                                value="5",label="Match length")]
        text = ("Send a %s invitation over Ragtime. Your friend can accept it "
                "from chat without leaving Ragtime." % info.name)
        if can_solo:
            text += " Leave the callsign blank to play locally."
        self.plugin.ask(
            "Start a game",
            fields=fields,
            text=text,
            ok="Start or invite" if can_solo else "Send invitation",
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
                opts=None
                if game=="poker" and "poker_variant" in values:
                    opts={"variant":values["poker_variant"],
                          "hands":int(values.get("poker_hands","5"))}
                elif game=="world-conquest":
                    opts={"rules":values.get("world_rules","quick")}
                sid = self._engine().create_game(game, peer=peer, options=opts)
            elif info.min_players == 1:
                sid = self._engine().create_game(game)
                self._engine().start_game(sid)
            else:
                raise ValueError("Enter the callsign of the friend you want to invite")
            self.selected = sid
            # The picker is a transient step, not the default lobby. Once a
            # match is created, return to Your Tables for easy navigation.
            self.lobby_view = "tables"
            self._layout(LOBBY, self._lobby_layout())
            self.plugin.refresh(LOBBY)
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

    def _hide(self, sid, hidden=True):
        """Local organization only: never forfeit or discard confirmed moves."""
        if not self._perform(self._engine().hide_game, sid, hidden):
            return
        tab = "game:" + sid
        if hidden:
            self.unread_chat.pop(sid, None)
            if tab in self.opened:
                self.plugin.close_tab(tab)
                self._forget(tab, clear_unread=True)
            self.filter = "all"
            self.selected = None
            self.show_lobby()
        else:
            self.filter = "all"
            self.selected = sid
            self.show_lobby()
        self.changed(sid)

    def _send_chat(self, tab, sid):
        body = self.drafts.get(tab, "").strip()
        if not body:
            return
        if len(body.encode("utf-8")) > 160:
            return self._error("Table messages may not exceed 160 bytes")
        if self._perform(self._engine().send_chat, sid, body):
            self.drafts[tab] = ""
            self.changed(sid)

    def _resync(self, tab, sid):
        row = self._session(sid)
        if not row or row["status"] not in ("active", "finished", "joining"):
            return
        old_synced = row.get("sync_at", 0)
        if self._perform(self._engine().request_sync, sid):
            latest = self._session(sid) or row
            # Sending a request is not receipt of the authoritative state.
            # The coordinator instead pushes its latest snapshot to peers.
            self.sync_feedback[tab] = {
                "start": self.plugin._clock(),
                "old_sync_at": old_synced,
                "host": row.get("coordinator") == self.plugin.call,
            }
            self._layout(tab, self._game_layout(latest, tab))
            self.plugin.refresh(tab)

    def _sync_message(self, tab, row):
        feedback = self.sync_feedback.get(tab)
        if not feedback:
            return None
        if row.get("sync_at", 0) > feedback["old_sync_at"]:
            return "STATE REFRESHED · REV %s" % row.get("revision", 0)
        if feedback["host"]:
            return "SYNC SNAPSHOT QUEUED FOR PEERS"
        if self.plugin._clock() - feedback["start"] > 18:
            return "STILL WAITING FOR SNAPSHOT · RESYNC TO RETRY"
        return "SYNC REQUEST QUEUED · AWAITING SNAPSHOT"

    def _replay_stop(self, tab):
        replay = self.replays.get(tab)
        if not replay:
            return
        timer = replay.get("timer")
        if timer is not None:
            timer.cancel()
        replay["timer"] = None
        replay["playing"] = False

    def _replay_open(self, tab, sid):
        try:
            frames = self._engine().replay_frames(sid)
        except (KeyError, ValueError, RuntimeError) as exc:
            return self._error(exc)
        if not frames or not any(f["revision"] > 0 for f in frames):
            return self._error("Instant Replay is available after a confirmed move.")
        self._replay_stop(tab)
        self.replays[tab] = {"frames": frames, "index": 0,
                             "timer": None, "playing": False}
        row = self._session(sid)
        if row:
            self._layout(tab, self._game_layout(row, tab))
            self.plugin.refresh(tab)

    def _replay_exit(self, tab):
        self._replay_stop(tab)
        self.replays.pop(tab, None)
        row = self._session(tab[5:])
        if row and tab in self.opened:
            self._layout(tab, self._game_layout(row, tab))
            self.plugin.refresh(tab)

    def _replay_step(self, tab, change):
        replay = self.replays.get(tab)
        if not replay:
            return
        self._replay_stop(tab)
        replay["index"] = _clamp(replay["index"] + change, 0,
                                  len(replay["frames"]) - 1)
        if tab in self.opened:
            row = self._session(tab[5:])
            if row:
                self._layout(tab, self._game_layout(row, tab))
            self.plugin.refresh(tab)

    def _replay_tick(self, tab, replay):
        # Timers may fire after tab close or after starting a different replay.
        if self.replays.get(tab) is not replay or not replay["playing"] or tab not in self.opened:
            return
        replay["timer"] = None
        if replay["index"] < len(replay["frames"]) - 1:
            replay["index"] += 1
            self.plugin.refresh(tab)
        if replay["index"] < len(replay["frames"]) - 1:
            replay["timer"] = self.plugin.after(0.85, self._replay_tick, tab, replay)
        else:
            replay["playing"] = False
            self._layout(tab, self._game_layout(self._session(tab[5:]), tab))
            self.plugin.refresh(tab)

    def _replay_toggle(self, tab):
        replay = self.replays.get(tab)
        if not replay:
            return
        if replay["playing"]:
            self._replay_stop(tab)
        else:
            if replay["index"] >= len(replay["frames"]) - 1:
                replay["index"] = 0
            replay["playing"] = True
            replay["timer"] = self.plugin.after(0.85, self._replay_tick, tab, replay)
        row = self._session(tab[5:])
        if row:
            self._layout(tab, self._game_layout(row, tab))
            self.plugin.refresh(tab)

    def _replay_command(self, tab, command):
        if command == "replay":
            return self._replay_open(tab, tab[5:])
        if command == "replay-exit":
            return self._replay_exit(tab)
        if command == "replay-prev":
            return self._replay_step(tab, -1)
        if command == "replay-next":
            return self._replay_step(tab, 1)
        if command == "replay-play":
            return self._replay_toggle(tab)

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
            and tab not in self.replays
        )
        can_forfeit = state == "active" and me in row.get("players", [])
        can_archive = state in ("finished", "cancelled") and not row.get("archived")
        can_restore = bool(row.get("archived"))
        can_hide = not bool(row.get("hidden"))
        can_unhide = bool(row.get("hidden"))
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
            if row.get("dice_history"):
                from .dice_events import describe_dice
                side.append(ui.label("⚄  CONFIRMED DICE HISTORY"))
                for dice in row["dice_history"]:
                    side.extend(ui.label(block) for block in _native_wrapped_blocks(
                        describe_dice(dice),width=28))
            side += [
                ui.label("MOVE HISTORY"),
                ui.table(
                    "move-history",
                    ["Rev", "Station", "Move"],
                    [
                        ui.cells(str(m["revision"]), m["actor"],
                                 _arcade_fit(str(m["description"]), 135, 12))
                        for m in moves
                    ],
                    value=str(self.selected_move_revisions.get(tab, moves[-1]["revision"])) if moves else None,
                ),
            ]
            if moves:
                chosen = self.selected_move_revisions.get(tab, moves[-1]["revision"])
                selected = next((m for m in moves if m["revision"] == chosen), moves[-1])
                side.append(ui.label("FULL MOVE DESCRIPTION"))
                side.extend(ui.label(block) for block in _native_wrapped_blocks(
                    "%s: %s" % (selected["actor"], selected["description"])))
        elif panel == "chat":
            side += [
                ui.label("TABLE CHAT"),
                ui.rows("chat-history", _native_chat_rows(history), follow=True)
                if history else ui.label("No messages yet."),
            ]
        elif panel == "guide":
            side.append(ui.label("HOW TO PLAY"))
            for i, instruction in enumerate(guide_for(info.key), 1):
                side.extend(ui.label(block) for block in _native_wrapped_blocks(
                    instruction, first_indent="%d. " % i, rest_indent="   "))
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
                *[ui.label(block) for block in _native_wrapped_blocks(
                    "%s · %s" % (row["last_move"].get("actor", ""),
                                  row["last_move"].get("description", ""))
                    if row.get("last_move") else "No moves yet.")],
                ui.label("GAME PROGRESS"),
                ui.label(
                    "%s confirmed move%s · Match %s"
                    % (
                        row.get("revision", 0),
                        "" if row.get("revision", 0) == 1 else "s",
                        self._match_number(row),
                    )
                ),
            ]
            if row.get("last_dice"):
                from .dice_events import describe_dice
                dice=row["last_dice"]
                side.append(ui.label("⚄  LAST CONFIRMED DICE · %s" % dice["actor"]))
                latest=dict(dice,rounds=dice["rounds"][-1:])
                side.extend(ui.label(block) for block in _native_wrapped_blocks(
                    describe_dice(latest),width=28))
                if len(row.get("dice_history") or [])>1:
                    side.append(ui.label("EARLIER BATTLES · SEE MOVES"))
            if row.get("invited"):
                side.extend(ui.label(block) for block in _native_wrapped_blocks(
                    "Invited: " + ", ".join(row["invited"])))
            if row.get("error"):
                side.extend(ui.label(block) for block in _native_wrapped_blocks(
                    "Radio: " + str(row["error"])))

        # A table is a narrow pane in Ragtime. Only show actions that are
        # meaningful *now*; recovery and management live in More.
        # Keep a native, keyboard-accessible path in More. Prominent CTAs are
        # drawn as branded canvas controls, not generic wxWidgets buttons.
        replay = self.replays.get(tab)
        toolbar = [ui.button("lobby", "← Arcade")]
        if replay:
            toolbar += [
                ui.button("replay-exit", "← Live game"),
                ui.button("replay-prev", "◀"),
                ui.button("replay-play", "Pause" if replay["playing"] else "Play"),
                ui.button("replay-next", "▶"),
            ]
        else:
            toolbar += [
                ui.button("sync", "↻ Resync", enabled=state in ("active", "finished", "joining")),
                ui.button("replay", "▶ Replay", enabled=row.get("revision", 0) > 0),
            ]
        # Opt-in Globus is the map; native pane becomes a compact command
        # desk with no second, competing territory map (SDK 1.8.0+).
        if info.key == "world-conquest":
            globe = self.bridge.world_globus
            on = globe.enabled_for(sid)
            blocked = globe.blocked_by_geography() and not on
            ready = globe.available() and bool((row.get("view") or {}).get("regions")) and not blocked
            tip = ("Finish or close Globus Geography before switching maps" if blocked
                   else "Use Globus as the map; native tab becomes a compact action panel" if ready
                   else "Requires Ragtime Globus support and Python SDK 1.8.0+")
            toolbar.insert(1, ui.button("globus", "↩ Back to map" if on else "🌍 Play on Globus",
                                        enabled=ready and not replay, tip=tip))
        table_actions = []
        if can_accept:
            table_actions.append(ui.item("accept", "Accept invitation"))
        if can_start:
            table_actions.append(ui.item("start", "Start game"))
        if can_invite:
            table_actions.append(ui.item("invite", "Invite another station"))
        if info.key not in NATIVE_GAMES:
            table_actions.append(ui.item("full", "Open full game"))
        table_actions.append(ui.item("web", "Open this game in browser"))
        if info.key == "world-conquest":
            on = self.bridge.world_globus.enabled_for(sid)
            table_actions.append(ui.item("globus", "Stop playing on Globus" if on else "Play on Globus",
                                         enabled=self.bridge.world_globus.available()
                                         and (on or not self.bridge.world_globus.blocked_by_geography())
                                         and bool((row.get("view") or {}).get("regions")) and not replay))
        if row.get("pending_action"):
            table_actions.append(ui.item("resend", "Resend pending move"))
        if table_actions:
            table_actions.append(ui.separator())
        if replay:
            table_actions = [
                ui.item("replay-prev", "Previous confirmed position"),
                ui.item("replay-play", "Pause replay" if replay["playing"] else "Play replay"),
                ui.item("replay-next", "Next confirmed position"),
                ui.item("replay-exit", "Return to live board"),
                ui.separator(),
            ]
        else:
            table_actions += [
                ui.item("sync", "Request resync", enabled=state in ("active", "finished", "joining")),
                ui.item("replay", "Instant Replay", enabled=row.get("revision", 0) > 0),
                ui.separator(),
            ]
        if state in ("active","joining","finished") and not replay:
            toolbar.append(ui.button("sync", "Send state" if row["coordinator"]==me else "Resync table",
                                     tip="Transmit current state" if row["coordinator"]==me else "Transmit a state request"))
        toolbar += [
            ui.stretch(),
            ui.menu(
                "more",
                "More",
                table_actions + [
                    ui.item("guide", "How to play"),
                    ui.item(
                        "sync", "Request game sync",
                        enabled=state in ("active", "finished", "joining"),
                    ),
                    ui.separator(),
                    ui.item("forfeit", "Forfeit game", enabled=can_forfeit),
                    ui.item("hide", "Set aside (keep game and moves)", enabled=can_hide),
                    ui.item("unhide", "Return to my tables", enabled=can_unhide),
                    ui.item("archive", "Archive completed game", enabled=can_archive),
                    ui.item("restore", "Restore archived game", enabled=can_restore),
                ],
            ),
        ]
        chat_controls = [
            ui.entry(
                "chat-input",
                value=self.drafts.get(tab, ""),
                placeholder="Message to the table",
                max=160,
                live=True,
                enabled=state in ("active", "finished", "lobby"),
            ),
            ui.button(
                "send-chat", "Transmit message", enabled=bool(self.drafts.get(tab, "").strip())
            ),
        ]
        if panel == "chat" and not replay:
            side.extend(chat_controls)
        bottom = []
        view = row.get("view") or {}
        if info.key == "dots-and-boxes" and state == "active":
            # Native keyboard fallback to the canvas. Only the 24 lines are
            # selectable; dots and box interiors are purely decorative.
            available = [cell for cell in view.get("cells", []) if cell.get("action")]
            options = []
            for cell in available:
                r,c=cell["row"],cell["col"]
                if r%2==0:
                    label="Row %d · columns %d–%d"%(r//2+1,(c+1)//2,(c+3)//2)
                else:
                    label="Column %d · rows %d–%d"%(c//2+1,(r+1)//2,(r+3)//2)
                options.append(ui.option(cell["action"][0],label))
            choices={cell["action"][0] for cell in available}
            selected=self.dots_selected.get(tab)
            if selected not in choices:
                selected=available[0]["action"][0] if available else None
                self.dots_selected[tab]=selected
            if options:
                bottom.append(ui.choice("dots-edge",options,value=selected,
                                       enabled=bool(can_play),
                                       tip="Keyboard alternative to selecting a gray line on the dots board"))
            bottom.append(ui.button("dots-draw","Draw selected line",
                                    enabled=bool(can_play and selected is not None)))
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
        if replay:
            frame = replay["frames"][replay["index"]]
            bottom = [ui.label("Instant Replay: confirmed states only · no RF or moves sent")]
            status = "%s · Replay revision %s · %s of %s" % (
                info.name, frame["revision"], replay["index"] + 1,
                len(replay["frames"]),
            )
        else:
            status = "%s  ·  %s%s" % (
                info.name,
                self._status(row),
                "  ·  Move pending" if row.get("pending_action") else "",
            )
        if row.get("archived"):
            status += "  ·  Archived locally"
        from .airtime_status import airtime_status
        status += "  ·  " + airtime_status(self.plugin.transport)
        if not replay and self.send_feedback:
            status += "  ·  " + self.send_feedback
        gossip=self._engine().score_gossip_status()
        if gossip["status"]=="countdown":
            toolbar.insert(1,ui.button("cancel-score-gossip",
                                       "Cancel gossip (%ds)"%gossip["seconds_remaining"]))
            status += " · Score gossip in %ds · cancel above"%gossip["seconds_remaining"]
        return {
            "title": ("%s #%s" % (info.name, self._match_number(row)))[:68],
            "toolbar": toolbar,
            "side": side,
            "bottom": bottom,
            "status": status,
            "canvas": ui.canvas(background=ARCADE["bg"], hover=True, keys=True),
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

    def _report_scores_to_dx(self):
        """Operator-initiated, internet-only upload to the existing cluster."""
        from .settings import Settings
        location=self.bridge.data_dir / "dx-scoreboard-settings.json"
        preferred=Settings.load(location).dx_cluster_url
        self.plugin.ask("Report Arcade bests to DX Cluster",
            fields=[ui.text_field("url","DX Cluster HTTPS URL",value=preferred,max=200)],
            text=("Optional: report your known bests, including other people's "
                  "original callsigns, to the existing DX Cluster website. "
                  "Your station is identified as the reporter. Scores are "
                  "unverified. No radio transmission."),
            ok="Share score records (internet)",tab=LOBBY,
            on_answer=self._report_scores_to_dx_answer)

    def _report_scores_to_dx_answer(self,values):
        if values is None:return
        engine=self._engine()
        if not engine:return self._error("No Radio Arcade station is ready")
        url=str(values.get("url","")).strip()
        from .dx_cluster import build_score_report,post_score_report
        from .settings import Settings
        import threading
        try:
            report=build_score_report(engine.store,self.plugin.call)
            if not report["scores"]:
                raise ValueError("No personal-best score records to share yet")
        except (ValueError,KeyError) as exc:
            self._error(exc);return
        def report_on_worker():
            try:response=post_score_report(url,report)
            except (ValueError,OSError) as exc:
                self.plugin.call_soon(lambda exc=exc:self._error(exc))
                return
            def completed():
                # Only persist after the target accepted the explicit report.
                config=Settings.load(self.bridge.data_dir / "dx-scoreboard-settings.json")
                config.dx_cluster_url=url
                config.save(self.bridge.data_dir / "dx-scoreboard-settings.json")
                self.plugin.tell("DX Cluster accepted %d newer bests (%d submitted)."
                    " Community reports are unverified." %
                    (response.get("accepted",0),len(report["scores"])),
                    title="Radio Arcade world scoreboard")
            self.plugin.call_soon(completed)
        threading.Thread(target=report_on_worker,daemon=True,
                         name="Arcade-DX-score-report").start()

    def control(self, tab, control, value, what):
        if tab not in self.opened:
            return
        if tab == "arcade:live":
            self._live_control(control,value,what)
            return
        if tab == "arcade:geo":
            self.bridge.geo_challenge.control(control,value,what)
            return
        if control == "world-score-share" and tab == LOBBY:
            self._report_scores_to_dx()
            return
        if control == "cancel-score-gossip":
            engine=self._engine()
            if engine:engine.cancel_score_gossip()
            self.changed()
            return
        if tab.startswith("watch:"):
            # Deliberately no path to the player engine's RF actions.
            if control == "lobby":
                self.show_lobby()
            return
        if control == "globus" and tab.startswith("game:"):
            sid = tab[5:]
            row = self._session(sid)
            if not row or row.get("game_id") != 17 or tab in self.replays:
                return
            if not self.bridge.world_globus.toggle(sid):
                self._error("Finish or close the Globus Geography quiz before switching maps"
                            if self.bridge.world_globus.blocked_by_geography()
                            else "Globus requires Ragtime and Python SDK 1.8.0+")
            self._layout(tab, self._game_layout(row, tab))
            self.plugin.refresh(tab)
            return
        if control in ("full", "web"):
            selected = tab[5:] if tab.startswith("game:") else None
            if control == "full":
                self.bridge.raise_full_window(selected)
            elif not self.bridge.open_web_window(selected):
                self._error("Web interface unavailable; enable the built-in web view")
            return
        if tab == LOBBY and control in ("actions", "table-actions"):
            if value in ("new", "find", "games", "scores", "live-games", "geo-launch", "hidden", "refresh", "full", "web") and control == "actions":
                self.control(tab, value, None, "")
            elif value in ("open", "accept", "archive", "restore", "hide", "unhide") and control == "table-actions":
                self.control(tab, value, None, "")
            return
        if tab == LOBBY:
            if control == "new":
                self._open_game_library()
            elif control == "find":
                self._find_players()
            elif control == "games" and value in {g.key for g in self._library_catalog()}:
                self.selected_game = str(value)
                if what == "open":
                    self._create(self.selected_game)
                else:
                    self._layout(LOBBY, self._lobby_layout())
                    self.plugin.refresh(LOBBY)
            elif control == "games":
                self._open_game_library()
            elif control == "live-games":
                self.show_live_games()
            elif control == "geo-launch":
                self.bridge.geo_challenge.open()
            elif control == "scores":
                self.lobby_view = "scores"
                self._layout(LOBBY, self._lobby_layout())
                self.plugin.refresh(LOBBY)
            elif control == "hidden":
                self._select_lobby_filter("hidden")
            elif control == "match-scope":
                if value in {"any"} | {g.key for g in self._catalog()}:
                    self.match_game = value
                    self._layout(LOBBY, self._lobby_layout())
                    self.plugin.refresh(LOBBY)
            elif control == "match-reply-games":
                self._edit_reply_games()
            elif control == "match-availability":
                self._toggle_match_availability(not self._engine().discovery_auto_reply)
            elif control == "call-cq":
                self._call_cq()
            elif control == "legacy-cq":
                self._call_cq(legacy=True)
            elif control == "legacy-game-wire":
                self.bridge.set_legacy_game_wire(value is True)
                self._layout(LOBBY, self._lobby_layout())
                self.plugin.refresh(LOBBY)
            elif control == "heard-cqs":
                if str(value) in {self._cq_id(r) for r in self._heard_cqs()}:
                    self.selected_cq = str(value)
                    if what == "open":
                        self._answer_cq(self.selected_cq)
                    else:
                        self._layout(LOBBY, self._lobby_layout())
            elif control == "answer-cq":
                self._answer_cq()
            elif control == "match-refresh":
                self._layout(LOBBY, self._lobby_layout())
                self.plugin.refresh(LOBBY)
            elif control == "refresh":
                self.changed()
            elif control == "filter" and value in {v for v, _ in LOBBY_FILTERS}:
                self._select_lobby_filter(value)
            elif control == "lobby-view" and value in {v for v, _ in LOBBY_VIEWS}:
                self.lobby_view = value
                self._layout(LOBBY, self._lobby_layout())
                self.plugin.refresh(LOBBY)
            elif control == "game-picker" and value in {g.key for g in self._library_catalog()}:
                self.selected_game = str(value)
                self._layout(LOBBY, self._lobby_layout())
                self.plugin.refresh(LOBBY)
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
            elif control == "hide" and self.selected:
                self._hide(self.selected, True)
            elif control == "unhide" and self.selected:
                self._hide(self.selected, False)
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
        elif control == "move-history" and what in ("pick", "open"):
            try:
                selected=int(value)
            except (TypeError,ValueError):
                return
            moves=self._engine().move_history(sid)
            if selected in {m["revision"] for m in moves}:
                self.selected_move_revisions[tab] = selected
                self._layout(tab, self._game_layout(row, tab))
                self.plugin.refresh(tab)
        elif control == "panel" and value in {v for v, _ in GAME_PANELS}:
            self.panels[tab] = value
            if value == "chat":
                self.unread_chat[sid] = 0
            self._layout(tab, self._game_layout(row, tab))
            self.plugin.refresh(tab)
        elif control == "more":
            if value in ("accept", "start", "invite", "resend", "full", "web", "globus", "sync",
                         "replay", "replay-prev", "replay-next", "replay-play", "replay-exit"):
                self._activate_canvas_action(tab, {"id": value, "sid": sid})
            elif value == "guide":
                self.panels[tab] = "guide"
                self._layout(tab, self._game_layout(row, tab))
            elif value == "forfeit" and row["status"] == "active":
                self._forfeit(sid)
            elif value == "hide" and not row.get("hidden"):
                self._hide(sid, True)
            elif value == "unhide" and row.get("hidden"):
                self._hide(sid, False)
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
            self._resync(tab, sid)
        elif control in ("replay", "replay-prev", "replay-next", "replay-play", "replay-exit"):
            self._replay_command(tab, control)
        elif control == "hide" and not row.get("hidden"):
            self._hide(sid, True)
        elif control == "unhide" and row.get("hidden"):
            self._hide(sid, False)
        elif control == "resend":
            if row.get("pending_action"):
                self._perform(self._engine().resend_pending_action, sid)
        elif control == "dots-edge":
            if row.get("game_id")==14:
                try: edge=int(value)
                except (TypeError,ValueError): return
                self.dots_selected[tab]=edge
        elif control == "dots-draw":
            if row.get("game_id")==14 and tab not in self.replays:
                edge=self.dots_selected.get(tab)
                available={cell["action"][0] for cell in (row.get("view") or {}).get("cells",[])
                           if cell.get("action")}
                if (edge in available and row["status"]=="active"
                        and row.get("current_player")==self.plugin.call
                        and not row.get("pending_action") and not row.get("resync_pending")):
                    self._perform(self._engine().legal_action,sid,bytes([edge]))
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

    def _canvas_button(self, canvas, tab, action, label, x, y, width, height,
                       *, variant="primary", sid=None):
        """Branded click target; native action menus supply keyboard fallback."""
        if tab.startswith("watch:") or width < 82 or height < 27 or y + height > canvas.height:
            return
        focused = self.action_focus.get(tab) == action
        hovered = self.action_hover.get(tab) == action
        active = focused or hovered or self.action_pressed.get(tab) == action
        if variant == "primary":
            accent = ARCADE["mint"]
            fill = "#50ffdc" if active else accent
            foreground = ARCADE["surface"]
            border = "#c2fff1" if active else "#00bfa2"
        else:
            accent = ARCADE["violet"]
            fill = "#27334f" if active else "#1b2940"
            foreground = ARCADE["text"]
            border = accent if active else "#475b78"
        canvas.pen(border, 2 if active else 1)
        canvas.brush(fill)
        canvas.rect(x, y, width, height, radius=9)
        canvas.text_colour(foreground)
        canvas.font(15, bold=True, family="sans")
        canvas.text(x + width / 2, y + height / 2,
                    _arcade_fit(label, width - 16, 15, bold=True), anchor="c")
        if focused:
            canvas.pen(accent, 1)
            canvas.brush(None)
            canvas.rect(x - 3, y - 3, width + 6, height + 6, radius=12)
        self.action_hitboxes.setdefault(tab, []).append(
            {"id": action, "sid": sid, "rect": (x, y, width, height)}
        )

    def _canvas_target(self, tab, x, y):
        return next((action for action in self.action_hitboxes.get(tab, ())
                     if _within(action["rect"], x, y)), None)

    def _activate_canvas_action(self, tab, action):
        """Use the same authoritative controls as native menus, not paint state."""
        command, sid = action["id"], action["sid"]
        if tab == 'arcade:live':
            if command in ('live-join','live-submit','live-edit-grid'):self._live_control(command)
            elif command.startswith('live-pick:'):
                self._live_control('live-choice',command.rsplit(':',1)[1],'pick')
            elif command=='live-send':self._live_control('live-transmit')
            return
        if tab == LOBBY:
            if command.startswith("filter:"):
                return self._select_lobby_filter(command.split(":", 1)[1])
            if command == "new":
                self._open_game_library()
            elif command == "find":
                self._find_players()
            elif command == "library":
                self._open_game_library()
            elif command == "library-back":
                self.lobby_view = "tables"
                self._layout(LOBBY, self._lobby_layout())
                self.plugin.refresh(LOBBY)
            elif command in ("library-prev", "library-next"):
                self.library_page = max(0, self.library_page + (1 if command.endswith("next") else -1))
                self._layout(LOBBY, self._lobby_layout())
                self.plugin.refresh(LOBBY)
            elif command == "geo-launch":
                self.bridge.geo_challenge.open()
                return
            elif command == "scores":
                self.lobby_view = "tables" if self.lobby_view=="scores" else "scores"
                self.plugin.refresh(LOBBY)
            elif command == "call-cq":
                self._call_cq()
            elif command.startswith("answer-cq:"):
                self._answer_cq(command.split(":", 1)[1])
            elif command.startswith("unhide:"):
                hidden_sid = command.split(":", 1)[1]
                if (row := self._session(hidden_sid)) and row.get("hidden"):
                    self._hide(hidden_sid, False)
            elif command in ("accept", "open") or command == "open:" + str(sid):
                row = self._session(sid)
                if not row:
                    return
                if command == "accept":
                    if row.get("status") != "invited" or row.get("coordinator") == self.plugin.call:
                        return
                    if not self._perform(self._engine().accept_invite, sid):
                        return
                self.show_game(sid)
            return
        if not tab.startswith("game:") or sid != tab[5:]:
            return
        row = self._session(sid)
        if row is None:
            return
        if command in ("replay", "replay-prev", "replay-next", "replay-play", "replay-exit"):
            return self._replay_command(tab, command)
        if command == "sync":
            return self._resync(tab, sid)
        if command == "globus":
            return self.control(tab, "globus", None, "")
        if tab in self.replays:
            return  # A replay is never allowed to make real moves.
        if command == "accept" and not (row["status"] == "invited" and
                                         row.get("coordinator") != self.plugin.call):
            return
        if command == "start":
            info = self._engine().registry.by_id(row["game_id"])
            if not (row["status"] == "lobby" and row.get("coordinator") == self.plugin.call
                    and not row.get("invited") and len(row.get("players", ())) >= info.min_players):
                return
        if command == "invite" and not (row["status"] == "lobby" and
                                          row.get("coordinator") == self.plugin.call):
            return
        self.control(tab, command, None, "")

    def key(self, e):
        """Arrow/Tab navigation inside a focused canvas; menus remain accessible."""
        if e.tab not in self.opened or e.tab.startswith("watch:") or getattr(e, "repeat", False):
            return
        if e.tab.startswith("game:"):
            row = self._session(e.tab[5:])
            if row and row["game_id"] == 18 and row.get("view", {}).get("version") == 3:
                if self._wayfarer_key(e, row):
                    return
        actions = self.action_hitboxes.get(e.tab, ())
        if not actions:
            return
        ids = [a["id"] for a in actions]
        if e.key in ("Tab", "Right", "Down", "Left", "Up"):
            current = self.action_focus.get(e.tab)
            step = -1 if e.key in ("Left", "Up") or (e.key == "Tab" and e.shift) else 1
            index = ids.index(current) if current in ids else (-1 if step > 0 else 0)
            self.action_focus[e.tab] = ids[(index + step) % len(ids)]
            self.plugin.refresh(e.tab)
        elif e.key in ("Enter", "Space", " "):
            action = next((a for a in actions if a["id"] == self.action_focus.get(e.tab)), None)
            if action:
                self._activate_canvas_action(e.tab, action)
        elif e.key == "Escape":
            self.action_focus.pop(e.tab, None)
            self.plugin.refresh(e.tab)

    def _wayfarer_key(self, event, row):
        """Text input over Ragtime's canvas Key.text events (no RF on edit)."""
        if row["status"] != "active" or row.get("current_player") != self.plugin.call:
            return False
        tab = event.tab
        draft = self.wayfarer_drafts.setdefault(tab, {
            "revision": row.get("revision"), "actions": [], "error": "",
            "text": "", "controls_open": False})
        typed = draft.get("text", "")
        if not getattr(event, "ctrl", False) and not getattr(event, "alt", False):
            character = getattr(event, "text", "") or ""
            if character and character.isprintable():
                # One event per Unicode character; hold to 256 chars (web limit).
                if len(typed) + len(character) <= 256:
                    draft["text"] = typed + character
                    draft["error"] = ""
                    self.plugin.refresh(tab)
                return True
        if event.key in ("Backspace", "Delete"):
            draft["text"] = typed[:-1]
            draft["error"] = ""
            self.plugin.refresh(tab)
            return True
        if event.key == "Enter" and typed.strip():
            self._wayfarer_action(tab, row, "text-send")
            return True
        if event.key == "Escape" and typed:
            draft["text"] = ""
            draft["error"] = ""
            self.plugin.refresh(tab)
            return True
        return False

    def paint(self, canvas):
        tab = canvas.tab
        if tab not in self.opened:
            return
        self.action_hitboxes[tab] = []
        _arcade_backdrop(canvas)
        if tab == LOBBY:
            self._paint_lobby(canvas)
            return
        if tab == "arcade:live":
            self._paint_live(canvas)
            return
        if tab == "arcade:geo":
            self.bridge.geo_challenge.paint(canvas)
            return
        if tab.startswith("watch:"):
            monitor = getattr(self.bridge, "spectators", None)
            row = monitor.session(tab[6:]) if monitor else None
            if row:
                self._paint_game(canvas, row, tab)
                # The generic board painters may prepare hitboxes. No spectator
                # surface can make a move, even if a game thinks it's our turn.
                self.action_hitboxes.pop(tab, None)
                self.hitboxes.pop(tab, None)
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
        sessions = [row for row in self._sessions() if not row.get("hidden")]
        _arcade_brand_mark(canvas, 24, 20, 28)
        canvas.text_colour(ARCADE["text"])
        canvas.font(24, bold=True)
        canvas.text(65, 15, "RADIO ARCADE")
        _arcade_eyebrow(canvas, 65, 46, "PLAY TOGETHER · OVER THE AIR",
                        width=max(80, w - 90))
        if w >= 490:
            canvas.brush(ARCADE["mint"])
            canvas.pen(None)
            canvas.circle(w - 144, 33, 4)
            _arcade_eyebrow(
                canvas, w - 131, 26, self.plugin.call or "NO STATION", ARCADE["mint"]
            )

        # New Game is the first branded CTA, and never triggers radio until
        # the operator completes the native confirmation form.
        if w >= 285:
            self._canvas_button(
                canvas, LOBBY, "new", "+  NEW GAME",
                max(24, w - 174), 59, 150, 31,
            )
        if w >= 355:
            self._canvas_button(
                canvas, LOBBY, "find", "FIND PLAYERS",
                24, 59, min(152, w - 203), 31, variant="secondary",
            )
        if w >= 490 or 285 <= w < 355:
            self._canvas_button(canvas, LOBBY, "scores", "🏆 SCORES",
                                185 if w >= 490 else 24, 59,
                                116 if w >= 490 else 112, 31, variant="secondary")

        stats = [
            (category, label, len(self._category_rows(category)), accent)
            for category, label, accent in LOBBY_METRICS
        ]
        cols = 5 if w >= 785 else 3 if w >= 315 else 2
        gap, margin = 10, 24
        stat_w = max(70, (w - 2 * margin - gap * (cols - 1)) / cols)
        for i, (category, label, count, accent) in enumerate(stats):
            col, stat_row = i % cols, i // cols
            x, y = margin + col * (stat_w + gap), 94 + stat_row * 76
            selected = self.filter == category and self.lobby_view == "tables"
            hovered = self.action_hover.get(LOBBY) == "filter:" + category
            focused = self.action_focus.get(LOBBY) == "filter:" + category
            _arcade_panel(canvas, x, y, stat_w, 66, accent=accent,
                          selected=selected or hovered or focused)
            # At 3 columns a full label can be wider than the tile; prefer
            # 'INVITES' rather than silently shrinking the entire caption.
            compact_label = "INVITES" if label == "INVITATIONS" and stat_w < 125 else label
            _arcade_eyebrow(canvas, x + 12, y + 9, compact_label,
                            accent if selected else ARCADE["muted"],
                            width=stat_w - 22)
            canvas.text_colour(ARCADE["text"])
            canvas.font(26, bold=True)
            canvas.text(x + 12, y + 26, str(count))
            if stat_w >= 125:
                _arcade_eyebrow(canvas, x + stat_w - 51, y + 43, "VIEW ›",
                                accent if selected or hovered else ARCADE["quiet"])
            self.action_hitboxes.setdefault(LOBBY, []).append({
                "id": "filter:" + category, "sid": None,
                "rect": (x, y, stat_w, 66),
            })
        # Preserve legacy canvas tab order: New, Find, filter counters.
        # Scores is also keyboard-accessible via the native lobby-view choice.
        actions=self.action_hitboxes.get(LOBBY,[])
        for pos,entry in enumerate(actions):
            if entry["id"]=="scores":
                actions.append(actions.pop(pos))
                break
        section_y = 94 + ((len(stats) + cols - 1) // cols) * 76 + 10
        if self.lobby_view == "scores":
            self._paint_scores_lobby(canvas, section_y)
            return
        if self.lobby_view == "games":
            self._paint_game_library(canvas, section_y)
            return
        if self.lobby_view == "match":
            self._paint_match_lobby(canvas, section_y)
            return
        if self.filter != "all" and self.lobby_view == "tables":
            self._paint_filtered_lobby(canvas, section_y)
            return
        # Prioritize a received invitation or a playable turn *above* the
        # catalog. A narrow Ragtime tab must never bury the one-tap action.
        attention = next(
            (r for r in sorted(sessions, key=self._attention_rank)
             if not r.get("archived") and self._attention_rank(r) <= 1),
            None,
        )
        if attention:
            is_invite = self._attention_rank(attention) == 0
            narrow = w < 425
            alert_h = 116 if narrow else 79
            accent = ARCADE["amber"] if is_invite else ARCADE["mint"]
            _arcade_panel(canvas, 24, section_y, max(120, w - 48), alert_h,
                          accent=accent, selected=True)
            _arcade_eyebrow(
                canvas, 40, section_y + 11,
                "NEW GAME INVITATION" if is_invite else "READY FOR YOUR MOVE",
                accent,
            )
            peer = ", ".join(self._other_stations(attention)) or "another station"
            canvas.text_colour(ARCADE["text"])
            canvas.font(17, bold=True)
            available = w - (260 if not narrow else 75)
            canvas.text(40, section_y + 32,
                        _arcade_fit(self._friendly_game(attention) + " · " + peer,
                                    available, 17, bold=True))
            if narrow:
                self._canvas_button(
                    canvas, LOBBY, "accept" if is_invite else "open",
                    "ACCEPT INVITATION" if is_invite else "OPEN TABLE",
                    40, section_y + 67, min(192, w - 80), 36,
                    variant="primary", sid=attention["id"],
                )
            else:
                self._canvas_button(
                    canvas, LOBBY, "accept" if is_invite else "open",
                    "ACCEPT INVITATION" if is_invite else "OPEN TABLE",
                    w - 213, section_y + 24, 175, 37,
                    variant="primary", sid=attention["id"],
                )
            section_y += alert_h + 13
        canvas.text_colour(ARCADE["text"])
        canvas.font(19, bold=True)
        canvas.text(24, section_y, "CHOOSE YOUR GAME")
        _arcade_eyebrow(
            canvas, 24, section_y + 26, "PLAY SOLO OR INVITE A STATION",
            width=w - 48,
        )

        catalog = self._library_catalog()
        game_cols = 3 if w >= 690 else 2 if w >= 430 else 1
        left, gap_x, gap_y, card_h = 24, 12, 12, 98
        card_w = max(100, (w - 2 * left - gap_x * (game_cols - 1)) / game_cols)
        top = section_y + 51
        # Leave some space for a context card if there is enough real estate.
        needs_library_button = len(catalog) > min(6, game_cols)
        reserved = 43 if needs_library_button else 0
        max_rows = max(0, int((h - top - 16 - reserved + gap_y) // (card_h + gap_y)))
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
            canvas.text_colour(ARCADE["text"])
            canvas.font(17, bold=True)
            canvas.text(x + 60, y + 10,
                        _arcade_fit(info.name, card_w - 76, 17, bold=True))
            _arcade_eyebrow(
                canvas,
                x + 60,
                y + 33,
                ("SOLO · GLOBUS · OFFLINE" if info.key == GEO_LIBRARY_KEY else
                 "PLAY IN RAGTIME" if info.key in NATIVE_GAMES else "FULL GAME UI"),
                accent, width=card_w - 72,
            )
            canvas.text_colour(ARCADE["muted"])
            canvas.font(14)
            canvas.text(x + 14, y + 55,
                        _arcade_fit(GAME_COPY.get(info.key, "Play over radio."),
                                    card_w - 28, 14))
            _arcade_eyebrow(
                canvas,
                x + 14,
                y + 80,
                ("1 PLAYER · PLAY SOLO" if info.key == GEO_LIBRARY_KEY else
                 "%d–%d STATIONS · INVITE" % (info.min_players, info.max_players)),
                width=card_w - 28,
            )
            self.home_hitboxes[LOBBY].append((x, y, card_w, card_h, info.key))

        used_rows = (len(visible) + game_cols - 1) // game_cols
        note_y = top + used_rows * (card_h + gap_y) + 2
        if len(catalog) > len(visible):
            # Keep an actual hitbox and visible button even on short windows;
            # the native dropdown/table provide the complete list without
            # attempting to scroll a non-scrolling canvas.
            self._canvas_button(
                canvas, LOBBY, "library",
                "VIEW ALL %d GAMES  ·  %d MORE ›" % (len(catalog), len(catalog)-len(visible)),
                24, note_y, min(310, max(100, w-48)), 30, variant="secondary",
            )
        if not catalog and top + 28 < h:
            _arcade_eyebrow(canvas, 24, top, "NO GAMES AVAILABLE IN THIS INSTALLATION")

        # The game list remains a native Ragtime table; this preview is a
        # shortcut to the most actionable game, not a competing session store.
        next_table = next(
            (
                r
                for r in sorted(sessions, key=self._attention_rank)
                if not r.get("archived") and self._attention_rank(r) <= 4
            ),
            None,
        )
        preview_y = note_y + (42 if len(catalog) > len(visible) else 4)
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
                canvas,
                39,
                preview_y + 10,
                "ACCEPT INVITATION"
                if self._attention_rank(next_table) == 0
                else "YOUR TURN"
                if self._attention_rank(next_table) == 1
                else "CONTINUE PLAYING",
                ARCADE["mint"],
            )
            canvas.text_colour(ARCADE["text"])
            canvas.font(14, bold=True)
            canvas.text(
                39, preview_y + 29,
                self._friendly_game(next_table)[
                    : (max(10, int((w - 245) / 7.3)) if w >= 450 else 28)
                ],
            )
            _arcade_eyebrow(
                canvas,
                39,
                preview_y + 54,
                (self._status(next_table) + "  ·  OPEN TABLE →")[:65],
            )
            self.home_session_hitboxes.append(
                (24, preview_y, max(100, w - 48), 79, next_table["id"])
            )
            if w >= 450 and not (attention and next_table["id"] == attention["id"]):
                is_invite = self._attention_rank(next_table) == 0
                self._canvas_button(
                    canvas, LOBBY,
                    "accept" if is_invite else "open",
                    "ACCEPT INVITE" if is_invite else "OPEN TABLE",
                    w - 189, preview_y + 24, 151, 36,
                    variant="primary" if is_invite else "secondary",
                    sid=next_table["id"],
                )

    def _paint_match_lobby(self, canvas, y):
        """Discovery cards use authoritative heard CQ messages, never guesses."""
        w = canvas.width
        rows = self._heard_cqs()
        self.home_hitboxes[LOBBY] = []
        self.home_session_hitboxes = []
        canvas.text_colour(ARCADE["text"])
        canvas.font(20, bold=True)
        canvas.text(24, y + 1, "FIND SOMEONE TO PLAY")
        _arcade_eyebrow(canvas, 24, y + 31,
                        "MATCHMAKING · " + self._match_mode().upper(),
                        ARCADE["violet"], width=w - 48)
        top = y + 53
        _arcade_panel(canvas, 24, top, max(120, w - 48), 105,
                      accent=ARCADE["violet"])
        _arcade_eyebrow(canvas, 40, top + 11,
                        "LOOKING FOR A GAME?", ARCADE["mint"])
        canvas.font(14)
        canvas.text_colour(ARCADE["text"])
        canvas.text(40, top + 35,
                    _arcade_fit("Broadcast a request. Replies appear here when heard.",
                                w - 78, 14))
        self._canvas_button(canvas, LOBBY, "call-cq", "CALL CQ · FIND PLAYERS",
                            40, top + 64, min(237, w - 80), 33)
        start = top + 119
        if self.cq_feedback:
            _arcade_eyebrow(canvas, 24, start,
                            self.cq_feedback, ARCADE["mint"], width=w - 48)
            start += 24
        _arcade_eyebrow(canvas, 24, start,
                        "PLAYERS  ·  %s" % len(rows),
                        ARCADE["muted"], width=w - 48)
        card_top = start + 27
        visible = min(len(rows), max(0, (canvas.height - card_top - 8) // 86))
        for i, row in enumerate(rows[:visible]):
            card_y = card_top + i * 86
            card_w = w - 48
            _arcade_panel(canvas, 24, card_y, card_w, 77, accent=ARCADE["mint"])
            canvas.text_colour(ARCADE["text"])
            canvas.font(17, bold=True)
            available = card_w - (163 if card_w >= 420 else 25)
            canvas.text(38, card_y + 11, _arcade_fit(row["callsign"], available, 17, bold=True))
            _arcade_eyebrow(canvas, 38, card_y + 38,
                            row["game"] + " · " + self._match_signal(row), ARCADE["violet"],
                            width=available)
            key = self._cq_id(row)
            if card_w >= 420:
                self._canvas_button(canvas, LOBBY, "answer-cq:" + key,
                                    "INVITE TO PLAY", 24 + card_w - 151,
                                    card_y + 20, 135, 36, variant="secondary")
            else:
                self.action_hitboxes.setdefault(LOBBY, []).append({
                    "id": "answer-cq:" + key, "sid": None,
                    "rect": (24, card_y, card_w, 77),
                })
        if not rows and canvas.height > card_top + 28:
            canvas.text_colour(ARCADE["muted"])
            canvas.font(15)
            canvas.text(24, card_top + 8, "No players yet. Call CQ or leave availability on.")
        if len(rows) > visible and visible:
            _arcade_eyebrow(canvas, 24, min(canvas.height - 11, card_top + visible * 86),
                            "%d more in the table at right" % (len(rows) - visible))

    def _paint_filtered_lobby(self, canvas, y):
        """Full-width actionable list, backed by the same filter as Ragtime's table."""
        rows = self._visible_sessions()
        self.home_hitboxes[LOBBY] = []
        self.home_session_hitboxes = []
        labels = dict(LOBBY_FILTERS)
        canvas.text_colour(ARCADE["text"])
        canvas.font(20, bold=True)
        canvas.text(24, y + 1, "%s · %d" % (labels.get(self.filter, "Games").upper(), len(rows)))
        _arcade_eyebrow(canvas, 24, y + 31,
                        "SELECT A GAME TO OPEN · ALL ACTIONS STAY IN RAGTIME",
                        ARCADE["muted"], width=canvas.width - 48)
        top, row_h, gap = y + 50, 88, 10
        available = max(0, int((canvas.height - top - 14 + gap) // (row_h + gap)))
        visible = rows[:min(500, available)]
        for i, row in enumerate(visible):
            x, card_y, card_w = 24, top + i * (row_h + gap), canvas.width - 48
            accent = _arcade_status_colour(row, self.plugin.call)
            selected = row["id"] == self.selected
            _arcade_panel(canvas, x, card_y, card_w, row_h,
                          accent=accent, selected=selected, radius=9)
            peer = ", ".join(self._other_stations(row)) or row.get("coordinator") or "Station"
            match = self._match_number(row)
            canvas.text_colour(ARCADE["text"])
            canvas.font(18, bold=True)
            title_room = card_w - (161 if card_w >= 430 else 32)
            canvas.text(x + 13, card_y + 9,
                        _arcade_fit(self._friendly_game(row), title_room,
                                    18, bold=True))
            canvas.text_colour(accent)
            canvas.font(16, bold=True)
            canvas.text(x + 13, card_y + 33,
                        _arcade_fit("WITH " + peer + " · MATCH #" + match,
                                    title_room if card_w >= 430 else card_w - 28,
                                    16, bold=True))
            canvas.text_colour(ARCADE["muted"])
            canvas.font(14)
            canvas.text(x + 13, card_y + 61,
                        _arcade_fit(self._status(row),
                                    title_room if card_w >= 430 else card_w - 28, 14))
            if card_w >= 430:
                hidden = self.filter == "hidden"
                action = "unhide:" + row["id"] if hidden else "open:" + row["id"]
                self._canvas_button(canvas, LOBBY, action,
                                    "RETURN TABLE" if hidden else "OPEN TABLE ›",
                                    x + card_w - 149, card_y + 17, 133, 41,
                                    variant="secondary", sid=row["id"])
            elif self.filter == "hidden":
                # On narrow windows a hidden-row click restores that game.
                self.action_hitboxes.setdefault(LOBBY, []).append({
                    "id": "unhide:" + row["id"], "sid": row["id"],
                    "rect": (x, card_y, card_w, row_h),
                })
            # The whole row opens a visible game; for hidden games the
            # explicit restore action above is the only direct row action.
            if self.filter != "hidden":
                self.home_session_hitboxes.append((x, card_y, card_w, row_h, row["id"]))
        if not rows:
            _arcade_panel(canvas, 24, top, max(120, canvas.width - 48), 106,
                          accent=ARCADE["violet"])
            canvas.text_colour(ARCADE["text"])
            canvas.font(18, bold=True)
            canvas.text(40, top + 19, "NO GAMES IN THIS CATEGORY")
            _arcade_eyebrow(canvas, 40, top + 55,
                            "Choose another counter or start a game.")
        elif len(rows) > len(visible):
            _arcade_eyebrow(canvas, 24,
                            min(canvas.height - 11, top + len(visible) * (row_h + gap)),
                            "%d MORE · SEE ALL IN THE TABLE LIST →" % (len(rows) - len(visible)),
                            ARCADE["violet"])

    def _paint_game_library(self, canvas, y):
        """Every installed game is discoverable in the canvas and native list.

        Paging is local UI only; it cannot enqueue a radio transmission.
        Choosing a game opens the same invite form as the original six tiles.
        """
        catalog=self._library_catalog()
        w,h=canvas.width,canvas.height
        self.home_hitboxes[LOBBY]=[]
        self.home_session_hitboxes=[]
        cols=3 if w>=700 else 2 if w>=440 else 1
        left,gap=24,11
        card_h=88
        top=y+78
        rows=max(1,int((max(0,h-top-54)+gap)//(card_h+gap)))
        count=max(1,cols*rows)
        page_count=max(1,(len(catalog)+count-1)//count)
        self.library_page=min(max(0,self.library_page),page_count-1)
        page=self.library_page
        canvas.font(20,bold=True);canvas.text_colour(ARCADE["text"])
        canvas.text(left,y,"ALL GAMES  ·  %d AVAILABLE"%len(catalog))
        _arcade_eyebrow(canvas,left,y+30,"SELECT A GAME FROM THE DROPDOWN AT RIGHT OR PICK A CARD",
                        ARCADE["violet"],width=w-48)
        self._canvas_button(canvas,LOBBY,"library-back","← ARCADE",left,y+43,110,30,variant="secondary")
        card_w=max(90,(w-left*2-(cols-1)*gap)/cols)
        for i,game in enumerate(catalog[page*count:(page+1)*count]):
            col,row=i%cols,i//cols
            x=left+col*(card_w+gap)
            yy=top+row*(card_h+gap)
            accent=GAME_ACCENTS.get(game.key,ARCADE["mint"])
            _arcade_panel(canvas,x,yy,card_w,card_h,accent=accent,
                          selected=game.key==self.selected_game)
            canvas.text_colour(accent);canvas.font(18,bold=True)
            canvas.text(x+12,yy+9,GAME_GLYPHS.get(game.key,"◈"))
            canvas.text_colour(ARCADE["text"]);canvas.font(15,bold=True)
            canvas.text(x+42,yy+9,_arcade_fit(game.name,card_w-54,15,bold=True))
            _arcade_eyebrow(canvas,x+12,yy+44,
                            "SOLO · GLOBUS · OFFLINE" if game.key == GEO_LIBRARY_KEY else
                            "PLAY IN RAGTIME" if game.key in NATIVE_GAMES else "FULL GAME UI",
                            accent,width=card_w-24)
            _arcade_eyebrow(canvas,x+12,yy+63,
                            "1 PLAYER · PLAY SOLO" if game.key == GEO_LIBRARY_KEY else
                            "%d–%d PLAYERS · INVITE"%(game.min_players,game.max_players),
                            width=card_w-24)
            self.home_hitboxes[LOBBY].append((x,yy,card_w,card_h,game.key))
        if page_count>1:
            nav_y=h-39
            if page>0:
                self._canvas_button(canvas,LOBBY,"library-prev","‹ PREV",left,nav_y,92,30,variant="secondary")
            if page+1<page_count:
                self._canvas_button(canvas,LOBBY,"library-next","NEXT ›",w-116,nav_y,92,30,variant="secondary")
            _arcade_eyebrow(canvas,w/2-26,nav_y+7,"%d/%d"%(page+1,page_count),
                            ARCADE["muted"])

    def _paint_scores_lobby(self, canvas, y):
        from .solo_scoreboard import solo_challenge_lines
        engine=self._engine()
        solo=engine.arcade_solo_challenges() if engine else []
        scores=engine.arcade_leaderboard(20) if engine else []
        solo_ids={challenge["game_id"] for challenge in solo}
        others=[r for r in scores if r["game_id"] not in solo_ids]
        canvas.font(20,bold=True);canvas.text_colour(ARCADE["amber"])
        canvas.text(24,y,"🏆  ARCADE HIGH SCORES")
        _arcade_eyebrow(canvas,24,y+31,"SOLO CHALLENGES · CALLSIGNS · UNVERIFIED HEARD CLAIMS",
                        width=canvas.width-48)
        self._canvas_button(canvas,LOBBY,"geo-launch","🌐  GLOBUS GEOGRAPHY · SOLO",
                            24,y+53,min(320,max(80,canvas.width-48)),36)
        top=y+106
        for challenge in solo:
            if top+112>canvas.height-8:
                break
            game_id=challenge["game_id"]
            title=("🌐 GLOBUS GEOGRAPHY" if game_id==19 else
                   next((g.name.upper() for g in engine.catalog()
                         if g.game_id==game_id),f"GAME #{game_id}"))
            _arcade_panel(canvas,24,top,max(120,canvas.width-48),108,accent=ARCADE["mint"])
            canvas.text_colour(ARCADE["amber"]);canvas.font(14,bold=True)
            canvas.text(36,top+8,_arcade_fit(title,canvas.width-77,14,bold=True))
            own_line,heard_line,target=solo_challenge_lines(challenge)
            canvas.text_colour(ARCADE["text"]);canvas.font(13,bold=True)
            canvas.text(36,top+33,_arcade_fit(own_line,canvas.width-77,13,bold=True))
            canvas.text_colour(ARCADE["blue"])
            canvas.text(36,top+54,_arcade_fit(heard_line,canvas.width-77,13,bold=True))
            canvas.text_colour(ARCADE["muted"]);canvas.font(11)
            canvas.text(36,top+78,_arcade_fit(target+" · Heard unverified",canvas.width-77,11))
            top+=115
        if not others:
            if not solo:
                canvas.font(14);canvas.text_colour(ARCADE["muted"])
                canvas.text(24,top,"Play a solo game or overhear a match to see scores.")
            return
        if top+45<canvas.height:
            _arcade_eyebrow(canvas,24,top+2,"OTHER GAME HIGH SCORES",ARCADE["violet"],width=canvas.width-48)
            top+=29
        for i,row in enumerate(others[:max(0,(canvas.height-top-10)//36)]):
            try:
                if row["game_id"]==19:
                    label="🌐  %s · Globus Geography"%row["player"]
                else:
                    game=engine.registry.by_id(row["game_id"])
                    label="%s  %s · %s" % (GAME_GLYPHS.get(game.key,"◈"),row["player"],game.name)
            except ValueError:
                label="✦  %s · Game #%s"%(row["player"],row["game_id"])
            row_top=top+i*36
            _arcade_panel(canvas,24,row_top,max(120,canvas.width-48),32,accent=ARCADE["violet"])
            canvas.text_colour(ARCADE["text"]);canvas.font(13,bold=True)
            canvas.text(35,row_top+8,_arcade_fit(label,max(85,canvas.width-180),13,bold=True))
            canvas.text_colour(ARCADE["amber"])
            canvas.text(canvas.width-35,row_top+8,f"{row['score']:,}",anchor="ne")
            if canvas.width>=560:
                _arcade_eyebrow(canvas,canvas.width-166,row_top+23,
                                ("BEST" if row.get("scoring_version")==2 else "LEGACY")+" · "+
                                ("HEARD" if row["source"]=="gossip" else "WITNESSED"))

    def _paint_game(self, canvas, row, tab):
        """Authoritative board, or a local replay; never mix them."""
        info = self._engine().registry.by_id(row["game_id"])
        replay = self.replays.get(tab)
        frame = replay["frames"][replay["index"]] if replay else None
        shown = dict(row, view=frame["view"], status="finished",
                     pending_action=None, _replay=True) if frame else row
        width = canvas.width
        _arcade_brand_mark(canvas, 22, 12, 24)
        _arcade_eyebrow(
            canvas, 56, 14, "RADIO ARCADE  /  LIVE GAME TABLE", ARCADE["violet"]
        )
        canvas.text_colour(ARCADE["text"])
        canvas.font(24, bold=True)
        title_space = width - (300 if width >= 540 else 48)
        canvas.text(22, 34,
                    _arcade_fit(info.name, title_space, 24, bold=True))
        players = row.get("players", [])
        if players:
            _arcade_eyebrow(
                canvas,
                24,
                63,
                ("  vs  ".join(players))[: max(12, int((width - 48) / 7.1))],
            )
        # Provisional actions are never the authoritative revision; a solid
        # board is drawn only after the coordinator commits the move.
        status_color = (
            ARCADE["violet"] if replay else
            ARCADE["amber"] if row.get("pending_action") else
            ARCADE["mint"] if self._sync_message(tab, row) else
            _arcade_status_colour(row, self.plugin.call)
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
            "SPECTATOR · READ ONLY · NO RADIO TRANSMISSIONS"
            if tab.startswith("watch:") else
            "REPLAY · REV %s · FRAME %s/%s · LOCAL ONLY" %
            (frame["revision"], replay["index"] + 1, len(replay["frames"]))
            if replay else
            "MOVE PROVISIONAL · AWAITING COMMIT"
            if row.get("pending_action") else
            self._sync_message(tab, row) or self._status(row).upper()
        )
        canvas.text_colour(status_color)
        canvas.font(15, bold=True)
        canvas.text(37, 95,
                    _arcade_fit(banner, width - (160 if width >= 465 else 68),
                                15, bold=True))
        if width >= 465:
            canvas.text_colour(ARCADE["muted"])
            canvas.font(13, bold=True)
            canvas.text(width - 34, 98,
                        "REV %s" % row.get("revision", 0), anchor="ne")
        cue = row.get("last_action_cue")
        if cue and not replay:
            canvas.text_colour(ARCADE["mint"])
            canvas.font(12, bold=True)
            label = "%s · %s" % (cue["actor"], " · ".join(cue.get("details") or [cue["description"]]))
            canvas.text(24, 128, _arcade_fit(label, width - 48, 12, bold=True))
        # Persistent turn-status strip, including pending radio commitment.
        tx_phase=("WAITING FOR COMMIT" if row.get("pending_action") or row.get("has_pending_action")
                  else "TX READY" if row.get("status")=="active" else "RX / IDLE")
        canvas.pen(None)
        canvas.brush(ARCADE["amber"] if tx_phase=="WAITING FOR COMMIT" else ARCADE["mint"])
        canvas.rect(24,120,max(20,width-48),3,radius=1)
        canvas.text_colour(ARCADE["muted"]);canvas.font(10,bold=True)
        if not cue: canvas.text(width-24,127,tx_phase,anchor="ne")
        self.hitboxes.pop(tab, None)
        if not tab.startswith("watch:") and not replay and row["status"] in ("active", "finished", "joining") and width >= 535:
            self._canvas_button(canvas, tab, "sync", "↻ RESYNC",
                                width - 264, 37, 112, 34, variant="secondary", sid=row["id"])
            if row.get("revision", 0) > 0:
                self._canvas_button(canvas, tab, "replay", "▶ REPLAY",
                                    width - 142, 37, 118, 34, variant="secondary", sid=row["id"])
        if shown["status"] not in ("active", "finished"):
            self._paint_waiting(canvas, shown, tab)
            return
        game = info.key
        if (shown.get("view") or {}).get("kind") == "world-conquest":
            self._paint_world_conquest(canvas, shown, tab)
        elif (shown.get("view") or {}).get("kind") == "table-game" and shown.get("game_id") == 18:
            self._paint_wayfarer(canvas, shown, tab)
        elif (shown.get("view") or {}).get("kind") == "table-game":
            self._paint_table_game(canvas, shown, tab)
        elif game in NATIVE_GRIDS:
            self._paint_grid(canvas, shown, tab, game)
        elif game == "nim":
            self._paint_nim(canvas, shown, tab)
        elif game == "hexxagon":
            self._paint_hex(canvas, shown, tab)
        elif game == "signal-siege":
            self._paint_siege(canvas, shown, tab)
        else:
            self._paint_game_summary(canvas, shown, info)
        if replay:
            self.hitboxes.pop(tab, None)
            self._paint_replay_strip(canvas, tab, frame, replay)
        elif row.get("provisional_view"):
            self._paint_provisional_hint(canvas, info.key, row)

    def _paint_replay_strip(self, canvas, tab, frame, replay):
        width, height = canvas.width, canvas.height
        if height < 305:
            return  # Keyboard controls remain available in the native toolbar.
        x, y, w = 24, height - 77, max(140, width - 48)
        _arcade_panel(canvas, x, y, w, 65, accent=ARCADE["violet"])
        desc = frame.get("description") or "Confirmed position"
        actor = frame.get("actor") or "History"
        text = "%s · %s" % (actor, desc)
        _arcade_eyebrow(canvas, x + 12, y + 8, text[:max(12, int((w - 23) / 6))],
                        ARCADE["violet"])
        if width < 465:
            return  # Native replay buttons are in the toolbar on small screens.
        labels = (("replay-prev", "◀ BACK"),
                  ("replay-play", "Ⅱ PAUSE" if replay["playing"] else "▶ PLAY"),
                  ("replay-next", "NEXT ▶"), ("replay-exit", "LIVE ↗"))
        gap, margin = 8, 12
        item_width = (w - margin * 2 - gap * 3) / 4
        for i, (action, label) in enumerate(labels):
            self._canvas_button(canvas, tab, action, label,
                                x + margin + i * (item_width + gap), y + 27,
                                item_width, 30, variant="secondary", sid=tab[5:])

    def _paint_provisional_hint(self, canvas, game, row):
        # Generic acknowledgement for complex native games; grid/hex/nim
        # overlays below additionally render the affected cells translucently.
        if game == "signal-siege":
            committed = row.get("view") or {}
            predicted = row.get("provisional_view") or {}
            a, b = committed.get("boss_hp"), predicted.get("boss_hp")
            line = ("PENDING ATTACK  ·  BOSS %s → %s HP" % (a, b)
                    if a is not None and b is not None and a != b else
                    "CARD ACTION PROVISIONAL · AWAITING COMMIT")
            canvas.text_colour("#fbbf24bb")
            canvas.font(13, bold=True)
            canvas.text(canvas.width / 2, canvas.height - 30, line, anchor="s")

    def _paint_waiting(self, canvas, row, tab):
        if tab.startswith("watch:"):
            width = canvas.width
            _arcade_panel(canvas, 24, 155, max(120, width - 48), 200, accent=ARCADE["blue"])
            canvas.font(19, bold=True)
            canvas.text_colour(ARCADE["text"])
            canvas.text(40, 184, "WAITING FOR OVERHEARD GAME STATE")
            canvas.font(13)
            canvas.text_colour(ARCADE["muted"])
            canvas.text(40, 224, "Watch only · no invitation accepted · no TX")
            canvas.text(40, 254, "The board appears after a START or SNAPSHOT is heard.")
            canvas.text(40, 281, "If earlier transmissions were missed, it may remain unavailable.")
            return
        width = canvas.width
        x, y, w = 24, 158, max(120, width - 48)
        _arcade_panel(canvas, x, y, w, 190, accent=ARCADE["violet"])
        title = (
            "INVITED BY " + str(row.get("coordinator") or "A STATION")
            if row["status"] == "invited"
            else "WAITING FOR " + ", ".join(row.get("invited", [])[:2])
            if row["status"] == "lobby" and row.get("invited")
            else "WAITING FOR STATIONS"
            if row["status"] == "lobby"
            else "CONNECTING THE TABLE"
            if row["status"] == "joining"
            else "TABLE NOT STARTED"
        )
        _arcade_eyebrow(canvas, x + 19, y + 14, "THE NEXT MOVE", ARCADE["violet"])
        canvas.text_colour(ARCADE["text"])
        canvas.font(19, bold=True)
        canvas.text(x + 19, y + 36,
                    _arcade_fit(title, w - 38, 19, bold=True))
        players = ", ".join(row.get("players", []) + row.get("invited", []))
        canvas.font(14)
        canvas.text_colour(ARCADE["muted"])
        canvas.text(x + 19, y + 72,
                    _arcade_fit(players or "No other stations yet", w - 38, 14))
        if row["status"] == "invited":
            prompt = "Accept this invitation to play together in Ragtime."
        elif row["status"] == "joining":
            prompt = "Acceptance sent. Waiting for the other station."
        elif row["status"] == "lobby" and row.get("invited"):
            prompt = "Invitation sent via Ragtime. You can return to chat."
        else:
            prompt = "Invite a friend or start when everyone is ready."
        canvas.text(x + 19, y + 101, _arcade_fit(prompt, w - 38, 14))
        info = self._engine().registry.by_id(row["game_id"])
        state = row["status"]
        actions = []
        if state == "invited" and row.get("coordinator") != self.plugin.call:
            actions.append(("accept", "ACCEPT INVITATION", "primary"))
        if state == "lobby" and row.get("coordinator") == self.plugin.call:
            if len(row.get("players", ())) >= info.min_players and not row.get("invited"):
                actions.append(("start", "START GAME", "primary"))
            if (not row.get("hosted") and
                    len(row.get("players", ())) + len(row.get("invited", ())) < info.max_players):
                actions.append(("invite", "INVITE ANOTHER", "secondary" if actions else "primary"))
        if info.key not in NATIVE_GAMES:
            actions.append(("full", "OPEN FULL GAME", "secondary" if actions else "primary"))
        available = max(0, w - 38)
        if available < 120:
            return  # The native action menu stays usable in very narrow tabs.
        if len(actions) > 1 and available >= 345:
            action_w = (available - 10) / 2
            positioned = [(i * (action_w + 10), action_w, action)
                          for i, action in enumerate(actions[:2])]
        else:
            positioned = [(0, min(194, available), actions[0])] if actions else []
        for offset, action_w, (action_id, label, variant) in positioned:
            self._canvas_button(
                canvas, tab, action_id, label, x + 19 + offset, y + 136,
                action_w, 38, variant=variant, sid=row["id"],
            )

    def _paint_world_conquest(self, canvas, row, tab):
        """Coastal map with a command desk *above* the map, even on small tabs.

        Geometry is local-only; all hitboxes remain in canvas coordinates.
        The primary RF actions never depend on available map height.
        """
        view=row["view"]
        key=(row["id"],row.get("revision"))
        plan=self.world_plan.get(tab)
        if not plan or plan["key"]!=key:
            plan={"key":key,"selected":None,"source":None,"target":None,"alloc":{}}
            self.world_plan[tab]=plan
        w,h=canvas.width,canvas.height
        colors=("#168d79","#b68039","#8867c0","#bf6673","#3f90bb","#baa151","#45596b")
        phase=view["phase"]
        active=(row.get("status")=="active" and row.get("current_player")==self.plugin.call
                and not row.get("pending_action") and not row.get("resync_pending")
                and not view.get("finished"))
        selected=plan["selected"]
        reg=view["regions"][selected] if selected is not None else None
        seat=view["turn_seat"]
        own=reg is not None and reg["owner"]==seat
        spent=sum(plan["alloc"].values())
        globus_on=(not row.get("_replay") and
                   self.bridge.world_globus.enabled_for(row["id"]))
        compact_pick=h<425 or w<420
        # The command row is prioritized over the map: no below-fold RF buttons.
        # When there is too little room to draw a clickable map, territory
        # cycling makes every phase fully playable without enlarging the tab.
        if phase=="reinforce":
            can_commit=(spent>0 and (spent==view["remaining"] or (
                view.get("step_actions") and len(plan["alloc"])==1)))
            commands=[
                ("commit","📡 PLACE" if 0<spent<view["remaining"] else "↗ COMMIT",
                 can_commit),
                ("add-rest","＋ ALL LEFT",own and spent<view["remaining"]),
                ("add-one","＋ ONE",own and spent<view["remaining"]),
                ("remove-one","− ONE",own and bool(plan["alloc"].get(selected))),
                (("next-owned" if compact_pick else "clear"),
                 ("NEXT OWNED ▶" if compact_pick else "CLEAR"),
                 (any(r["owner"]==seat for r in view["regions"]) if compact_pick else spent>0))]
            if view.get("rules")=="classic" and view.get("card_sets"):
                commands.insert(0,("trade","♣ TRADE SET 📡",True))
        elif phase=="attack":
            ready=plan["source"] is not None and plan["target"] is not None and (
                plan["target"] in view["regions"][plan["source"]]["neighbors"])
            commands=([("attack","⚄ ROLL 📡",bool(ready)),
                       ("attack-all","⚔ FIGHT ALL 📡",bool(ready)),
                       ("attack-end","END ATTACKS ↗",True)]
                      if view.get("step_actions") else
                      [("attack","⚔ ATTACK ↗",bool(ready)),("attack-end","END ATTACKS ↗",True)])
            if compact_pick:
                sources=[r for r in view["regions"] if r["owner"]==seat and r["armies"]>1]
                choices=([] if plan["source"] is None else [
                    t for t in view["regions"][plan["source"]]["neighbors"]
                    if view["regions"][t]["owner"]!=seat])
                commands.extend((("next-source","NEXT FROM ▶",bool(sources)),
                                 ("next-target","NEXT ENEMY ▶",bool(choices))))
        elif phase=="fortify":
            ready=plan["source"] is not None and plan["target"] is not None and (
                plan["source"]!=plan["target"])
            commands=[("move-one","♟ MOVE 1 ↗",bool(ready)),
                      ("move-max","MOVE MAX ↗",bool(ready)),("turn-end","END TURN ↗",True)]
            if compact_pick:
                sources=[r for r in view["regions"] if r["owner"]==seat and r["armies"]>1]
                commands.extend((("next-source","NEXT FROM ▶",bool(sources)),
                                 ("next-friendly","NEXT ALLY ▶",plan["source"] is not None)))
        else:
            commands=[]
        cols=3 if w>=500 else 2
        rows=(len(commands)+cols-1)//cols
        cmd_y=147
        cmd_w=max(65,(w-42-(cols-1)*7)/cols)
        cmd_h=32
        controls=[]
        canvas.brush("#183746");canvas.pen("#7d7357",1)
        canvas.rect(12,131,max(90,w-24),max(48,rows*39+34),radius=10)
        canvas.font(11,bold=True);canvas.text_colour("#f4d58d")
        headline={"reinforce":"✦  MUSTER ARMIES","attack":"⚔  BATTLE ORDERS",
                  "fortify":"♟  REDEPLOY","finished":"🏆  VICTORY"}
        canvas.text(24,135,headline.get(phase,"WORLD CONQUEST"))
        if phase=="reinforce":
            canvas.text_colour("#d3e4db")
            canvas.text(max(150,w-25),135,"%d / %d PLACED"%(spent,view["remaining"]),anchor="ne")
        for i,(action,label,allowed) in enumerate(commands):
            x=20+(i%cols)*(cmd_w+7)
            y=cmd_y+(i//cols)*39
            enabled=active and allowed
            primary=i==0
            canvas.brush("#e9c67c" if enabled and primary else
                         "#294d5d" if enabled else "#263643")
            canvas.pen("#ffefbd" if enabled and primary else "#587e83" if enabled else "#425361",1)
            canvas.rect(x,y,cmd_w,cmd_h,radius=7)
            canvas.font(10 if w<410 else 11,bold=True)
            canvas.text_colour("#203b35" if enabled and primary else
                               "#f2eadb" if enabled else "#758993")
            canvas.text(x+cmd_w/2,y+cmd_h/2,_arcade_fit(label,cmd_w-10,11,bold=True),anchor="c")
            if enabled:
                controls.append((x,y,cmd_w,cmd_h,action))
        if compact_pick and phase in ("reinforce","attack","fortify"):
            summary_y=131+max(48,rows*39+34)-15
            source_id=plan["source"];target_id=plan["target"]
            selected_name=(reg["name"] if reg is not None else "CHOOSE A REGION")
            detail=(selected_name if phase=="reinforce" else
                    ("FROM "+view["regions"][source_id]["name"] if source_id is not None
                     else "PICK A SOURCE")+
                    (" → "+view["regions"][target_id]["name"] if target_id is not None
                     else " → PICK DESTINATION"))
            canvas.font(10,bold=True);canvas.text_colour("#f6e8c1")
            canvas.text(22,summary_y,_arcade_fit(detail,max(110,w-46),10,bold=True))
        map_top=131+max(48,rows*39+34)+25
        if globus_on:
            # The same action strip controls the game; Globus now owns the
            # large map. Keep the selected territory and staged action in a
            # compact confirmation pane, not another distorted world image.
            if map_top + 30 < h:
                space=h-map_top-15
                canvas.brush("#122e3d");canvas.pen("#537d86",1)
                canvas.rect(12,map_top-8,max(90,w-24),min(126,space),radius=9)
                canvas.text_colour("#a8f3db");canvas.font(13,bold=True)
                canvas.text(24,map_top+7,"🌍  WORLD MAP ON GLOBUS")
                canvas.text_colour("#b7cadb");canvas.font(11)
                canvas.text(24,map_top+30,_arcade_fit(
                    "Click a territory on Globus · right-click for actions",
                    max(90,w-49),11))
                source_id,target_id=plan["source"],plan["target"]
                if phase=="reinforce":
                    selection=(reg["name"] if reg else "Choose your territory on Globus")
                    selected_info=(f" · {reg['armies']} armies" if reg else "")
                    detail=selection+selected_info+f" · {spent}/{view['remaining']} planned"
                else:
                    start=(view["regions"][source_id]["name"] if source_id is not None else "Choose source")
                    end=(view["regions"][target_id]["name"] if target_id is not None else "Choose target")
                    detail=start+"  →  "+end
                if map_top+59<h:
                    canvas.text_colour("#ffdf95");canvas.font(12,bold=True)
                    canvas.text(24,map_top+51,_arcade_fit(detail,max(90,w-49),12,bold=True))
            self.hitboxes[tab]={"kind":"world-conquest","sid":row["id"],
                                "revision":row.get("revision"),"polygons":[],
                                "controls":controls}
            return
        # Short tabs still get the same action strip; the map shrinks first.
        available=max(0,h-map_top-43)
        scale=min(max(0,w-28)/900,available/355)
        polygons=[]
        if scale>=.16:
            x0=(w-900*scale)/2
            y0=map_top
            def project(point):
                lon,lat=point
                return (x0+(lon+180)*2.5*scale,y0+(86-lat)*2.4*scale)
            canvas.brush("#0c293f");canvas.pen("#a78455",1.5)
            canvas.rect(12,y0-8,max(90,w-24),355*scale+16,radius=8)
            for latitude in (-30,0,30,60):
                grid_y=project((0,latitude))[1]
                canvas.pen("#28516a",.5)
                canvas.line(x0,grid_y,x0+900*scale,grid_y)
            for region in view["regions"]:
                marked=region["id"] in (selected,plan["source"],plan["target"])
                adjacent=(plan["source"] is not None
                          and region["id"] in view["regions"][plan["source"]]["neighbors"])
                changed=region["id"] in (row.get("last_action_cue") or {}).get("indices",[])
                canvas.pen("#ffe29b" if changed else "#f8e9bb" if marked else "#86c5d1" if adjacent else "#11354a",
                           3 if changed else 2 if marked else 1)
                canvas.brush(colors[region["owner"]])
                for ring in region.get("polygons",[region["polygon"]]):
                    pts=[project(point) for point in ring]
                    canvas.polygon(pts)
                    polygons.append((region["id"],pts))
            for region in view["regions"]:
                x,y=project((region["lon"],region["lat"]))
                marked=region["id"] in (selected,plan["source"],plan["target"])
                radius=max(3.8,min(10,11*scale))
                canvas.pen("#fff4c3" if marked else colors[region["owner"]],1.3)
                canvas.brush("#112a37");canvas.circle(x,y,radius)
                canvas.font(max(7,int(radius)),bold=True)
                canvas.text_colour("#fffdf0")
                canvas.text(x,y,str(region["armies"]),anchor="c")
            bottom=y0+355*scale+12
        else:
            canvas.text_colour("#b6cfd0");canvas.font(11)
            if h>=map_top+24:
                canvas.text(18,h-18,"MAP HIDDEN · USE NEXT REGION CONTROLS")
            bottom=map_top+24
        canvas.text_colour("#f5e8c2");canvas.font(11,bold=True)
        if reg:
            label=reg["name"]+"  ·  "+str(reg["armies"])+" armies"
            label+="  ·  "+("NEUTRAL" if reg["owner"]==6 else view["scores"][reg["owner"]]["name"])
        else:
            label="SELECT A TERRITORY TO PLAN YOUR MOVE"
        # Keep all summary text inside the canvas (important on tiny tabs).
        if bottom<h-13:
            canvas.text(20,bottom,_arcade_fit(label,max(100,w-35),11,bold=True))
        self.hitboxes[tab]={
            "kind":"world-conquest","sid":row["id"],"revision":row.get("revision"),
            "polygons":polygons,"controls":controls,
        }

    def _world_action(self, tab, hit, row, action):
        view=row["view"]
        plan=self.world_plan.get(tab)
        if not plan:
            return
        seat=view["turn_seat"]
        selected=plan["selected"]
        alloc=plan["alloc"]
        spent=sum(alloc.values())
        source,target=plan["source"],plan["target"]
        r=view["regions"]
        if action in ("next-owned","next-source","next-target","next-friendly"):
            if action=="next-owned":
                choices=[region["id"] for region in r if region["owner"]==seat]
                current=selected
            elif action=="next-source":
                choices=[region["id"] for region in r
                         if region["owner"]==seat and region["armies"]>1]
                current=source
            elif action=="next-target":
                choices=([i for i in r[source]["neighbors"] if r[i]["owner"]!=seat]
                         if source is not None else [])
                current=target
            else:
                reachable={source} if source is not None else set()
                frontier=list(reachable)
                while frontier:
                    from_id=frontier.pop()
                    for i in r[from_id]["neighbors"]:
                        if i not in reachable and r[i]["owner"]==seat:
                            reachable.add(i);frontier.append(i)
                choices=sorted(i for i in reachable if i!=source and
                      (view.get("rules")!="classic" or i in r[source]["neighbors"]))
                current=target
            if choices:
                next_index=(choices.index(current)+1 if current in choices else 0)%len(choices)
                chosen=choices[next_index]
                if action=="next-owned":plan["selected"]=chosen
                elif action=="next-source":
                    plan["source"]=chosen;plan["target"]=None;plan["selected"]=chosen
                else:
                    plan["target"]=chosen;plan["selected"]=chosen
        elif action=="add-one" and selected is not None and r[selected]["owner"]==seat and spent<view["remaining"]:
            alloc[selected]=alloc.get(selected,0)+1
        elif action=="add-rest" and selected is not None and r[selected]["owner"]==seat and spent<view["remaining"]:
            alloc[selected]=alloc.get(selected,0)+view["remaining"]-spent
        elif action=="remove-one" and selected is not None and alloc.get(selected,0)>0:
            alloc[selected]-=1
            if not alloc[selected]: del alloc[selected]
        elif action=="clear": alloc.clear()
        elif action=="trade" and view.get("rules")=="classic" and view.get("card_sets"):
            self._perform(self._engine().legal_action,hit["sid"],
                          bytes((0x13,*view["card_sets"][0])))
        elif action=="commit" and spent>0 and (spent==view["remaining"] or
                                               (view.get("step_actions") and len(alloc)==1)):
            pairs=sorted(alloc.items())
            data=((bytes((0x10,pairs[0][0])) if pairs[0][1]==view["remaining"]
                   else bytes((0x12,pairs[0][0],pairs[0][1]))) if len(pairs)==1
                  else bytes((0x11,)+tuple(v for pair in pairs for v in pair)))
            self._perform(self._engine().legal_action,hit["sid"],data)
        elif action in ("attack","attack-all") and source is not None and target is not None:
            if (target in r[source]["neighbors"] and r[source]["owner"]==seat
                and r[target]["owner"]!=seat and r[source]["armies"]>1):
                self._perform(self._engine().legal_action,hit["sid"],
                              bytes((0x21 if action=="attack" and view.get("step_actions")
                                     else 0x20,source,target,
                                     min(3,r[source]["armies"]-1) if view.get("rules")=="classic" else 3,0)))
        elif action=="attack-end":
            self._perform(self._engine().legal_action,hit["sid"],b"\x30")
        elif action in ("move-one","move-max") and source is not None and target is not None:
            if (source!=target and r[source]["owner"]==r[target]["owner"]==seat and
                    r[source]["armies"]>1 and
                    (view.get("rules")!="classic" or target in r[source]["neighbors"])):
                amount=1 if action=="move-one" else min(255,r[source]["armies"]-1)
                self._perform(self._engine().legal_action,hit["sid"],
                              bytes((0x40,source,target,amount)))
        elif action=="turn-end":
            self._perform(self._engine().legal_action,hit["sid"],b"\x41")
        self.plugin.refresh(tab)
        self.bridge.world_globus.refresh_focus()

    def _paint_wayfarer(self, canvas, row, tab):
        """Compact adventure canvas: local travel and visibly marked RF play."""
        from .games.wayfarer import ACTION_NAMES
        from textwrap import wrap
        view = row["view"]
        draft = self.wayfarer_drafts.get(tab)
        if draft is None or (draft["revision"] != row.get("revision") and view.get("version") != 3):
            draft = {"revision": row.get("revision"), "actions": [], "error": "",
                     "text": "", "controls_open": False}
            self.wayfarer_drafts[tab] = draft
        draft["revision"] = row.get("revision")
        actions = draft["actions"]
        active = (row["status"] == "active" and row.get("current_player") == self.plugin.call
                  and (view.get("version") == 3 or
                       (not row.get("pending_action") and not row.get("resync_pending"))))
        preview = None
        if row["status"] == "active":
            try:
                game = self._engine().registry.by_id(row["game_id"])
                state = game.decode_state(row["state"])
                if view.get("version") == 3:
                    from .games.wayfarer_local import simulate
                    local = self._engine().store.load_wayfarer_local(row["id"],self.plugin.call)
                    preview = simulate(state, row["players"].index(self.plugin.call),
                                       local["position"], local["events"], bytes(actions))
                else:
                    preview = game.preview_expedition(state, tuple(row["players"]),
                                                       row["current_player"], bytes(actions))
                draft["error"] = ""
            except (ValueError, IndexError) as exc:
                draft["error"] = str(exc)
        canvas.text_colour(ARCADE["text"])
        canvas.font(13, bold=True)
        canvas.text(20, 134, "✦  W A Y F A R E R   ·   THE LOST ROAD")
        canvas.font(19, bold=True)
        canvas.text_colour(ARCADE["amber"])
        canvas.text(20, 157, (preview.get("room") if preview else view.get("room", "Unknown room")).title()[:35])
        canvas.text_colour(ARCADE["text"])
        canvas.font(12)
        description = preview["description"] if preview else view.get("description", "")
        max_chars = max(24, int((canvas.width - 45) / 7))
        for i, line in enumerate(wrap(description, max_chars)[:3]):
            canvas.text(20, 183 + i * 17, line)
        canvas.text_colour(ARCADE["muted"])
        canvas.font(11)
        position = preview.get("location") if preview else view.get("location", 0)
        inventory = ", ".join(preview["inventory"] if preview else view.get("inventory", [])) or "empty"
        canvas.text(20, 240, f"🧭 {position%16+1},{position//16+1}    ✧ {view.get('provisional_score',0)} relics"
                    f"    🗝 {inventory[:max(8,max_chars-38)]}")
        journal = view.get("journal", {})
        canvas.text(20, 256, "📖 %d rooms  ·  ◈ %d discoveries queued  ·  📡 only on sending actions" %
                    (journal.get("explored", 0), view.get("pending_count", 0)))
        # A real keyboard-driven expedition prompt occupies the primary
        # surface. The button gamepad is optional, closed by default.
        typed = draft.get("text", "")
        typed_error = ""
        typed_rf = False
        typed_ok = False
        if view.get("version") == 3 and typed.strip() and active:
            try:
                typed_preview = self._engine().preview_wayfarer(row["id"], typed)
                typed_rf = bool(typed_preview.get("will_transmit"))
                typed_ok = True  # 'look' and 'camp' also work via Enter.
            except (KeyError, ValueError) as exc:
                typed_error = str(exc)
        canvas.brush(ARCADE["raised"])
        canvas.pen(ARCADE["violet"], 1)
        canvas.rect(20, 273, max(120, canvas.width - 40), 38, radius=8)
        canvas.text_colour(ARCADE["mint"] if typed else ARCADE["muted"])
        canvas.font(12, bold=bool(typed))
        prompt = "> " + (typed if typed else "type: east 2, search, take sigil, camp ...")
        canvas.text(30, 285, prompt[-max(20, int((canvas.width-78)/7)):])
        canvas.text_colour(ARCADE["amber"] if typed_error else ARCADE["muted"])
        canvas.font(11)
        canvas.text(22, 317, (typed_error or
                    "Enter to explore · 📡 marks any transmission")[:max(20,int((canvas.width-50)/7))])
        if draft.get("controls_open"):
            formatted = " › ".join(ACTION_NAMES[action].upper() for action in actions)
            canvas.text_colour(ARCADE["mint"])
            canvas.text(22, 331, ("BUTTON ROUTE %d/8: %s" %
                        (len(actions), formatted or "choose a direction"))[:max_chars])
        if draft.get("error"):
            canvas.text_colour(ARCADE["amber"])
            canvas.font(11)
            canvas.text(22, 333, draft["error"][:max_chars])
        obj = preview.get("object") if preview else view.get("object")
        from .games.wayfarer_local import transmit_intent
        can_radio = bool(self._engine().tx_enabled and not row.get("pending_action"))
        radio_intent = (view.get("version") == 3 and bool(preview)
                        and transmit_intent(state, row["players"].index(self.plugin.call),
                                            preview["pending_events"], bytes(actions),
                                            can_send=can_radio))
        camp_intent = (view.get("version") == 3 and bool(preview)
                       and transmit_intent(state, row["players"].index(self.plugin.call),
                                           preview["pending_events"], b"",
                                           can_send=can_radio, camp=True))
        if view.get("version") == 3:
            options = [("text-send", "▶ SET OUT  📡" if typed_rf else "▶ SET OUT"),
                       ("toggle-controls", ("▾ HIDE BUTTONS" if draft.get("controls_open")
                                            else "▸ SHOW CONTROLS"))]
            if draft.get("controls_open"):
                options += [("north", "↑ NORTH"), ("east", "EAST →"),
                            ("south", "↓ SOUTH"), ("west", "← WEST"),
                            ("search", "🔎 SEARCH")]
                if obj == "sigil":
                    options.append(("take", "✦ TAKE SIGIL"))
                if obj == "vault":
                    options.extend((f"answer {d}", "ANSWER " + d.upper()[0]) for d in
                                   ("north", "east", "south", "west"))
                options += [("undo", "↶ UNDO"), ("clear", "CLEAR"),
                            ("send", "▶ PLAY BUTTON ROUTE  📡" if radio_intent
                                     else "▶ PLAY BUTTON ROUTE")]
                if camp_intent:
                    options.append(("camp", "⛺ MAKE CAMP  📡"))
        else:
            options = [("north", "NORTH"), ("east", "EAST"), ("south", "SOUTH"),
                       ("west", "WEST"), ("search", "SEARCH"), ("take", "TAKE SIGIL"),
                       ("answer north", "ANSWER N"), ("answer east", "ANSWER E"),
                       ("answer south", "ANSWER S"), ("answer west", "ANSWER W"),
                       ("undo", "UNDO"), ("clear", "CLEAR"), ("send", "TRANSMIT")]
        rects = []
        columns = (4 if canvas.width >= 420 else 3) if draft.get("controls_open") else 2
        width = max(68, (canvas.width - 40) / columns)
        obj = preview.get("object") if preview else view.get("object")
        for i, (command, label) in enumerate(options):
            x = 20 + (i % columns) * width
            y = 350 + (i // columns) * 34
            interactive = command in (*("north", "east", "south", "west", "search"), "take") or command.startswith("answer ")
            enabled = active and (len(actions) < 8 if interactive else bool(actions))
            if command == "take": enabled = enabled and obj == "sigil"
            if command.startswith("answer "): enabled = enabled and obj == "vault" and bool(preview and preview["inventory"])
            if command == "send": enabled = enabled and not draft.get("error")
            if command == "text-send": enabled = active and typed_ok and not typed_error
            if command == "toggle-controls": enabled = True
            if command == "camp": enabled = active and camp_intent
            canvas.brush(ARCADE["raised"])
            canvas.pen(ARCADE["muted"], 1)
            canvas.rect(x+2, y+2, width-4, 29, radius=5)
            canvas.text_colour(ARCADE["text"] if enabled else ARCADE["muted"])
            canvas.font(11, bold=command in ("send","text-send"))
            canvas.text(x+9, y+10, label)
            if enabled: rects.append((x, y, width, 33, command))
        self.hitboxes[tab] = dict(kind="wayfarer", sid=row["id"],
                                 revision=row.get("revision"), rects=rects)

    def _wayfarer_action(self, tab, row, command):
        from .games.wayfarer import DIRECTIONS, ACTION_NAMES
        draft = self.wayfarer_drafts.get(tab)
        if draft is None or (draft["revision"] != row.get("revision") and
                             row["view"].get("version") != 3):
            return
        draft["revision"] = row.get("revision")
        if (row["status"] != "active" or row.get("current_player") != self.plugin.call
                or (row["view"].get("version") != 3 and
                    (row.get("pending_action") or row.get("resync_pending")))):
            return
        actions = draft["actions"]
        if command == "toggle-controls" and row["view"].get("version") == 3:
            draft["controls_open"] = not draft.get("controls_open", False)
            self.plugin.refresh(tab)
            return
        if command == "text-send" and row["view"].get("version") == 3:
            command_text = draft.get("text","").strip()
            if not command_text:
                return
            try:
                self._engine().preview_wayfarer(row["id"],command_text)
            except (KeyError, ValueError) as exc:
                draft["error"] = str(exc)
                self.plugin.refresh(tab)
                return
            if self._perform(self._engine().play_wayfarer, row["id"],command_text):
                draft["text"] = ""
            return
        if command == "camp" and row["view"].get("version") == 3:
            self._perform(self._engine().play_wayfarer, row["id"], "camp")
        elif command == "send":
            if actions and not draft.get("error"):
                if row["view"].get("version") == 3:
                    operation = self._engine().play_wayfarer
                    payload = ", ".join(ACTION_NAMES[i] for i in actions)
                else:
                    operation = self._engine().legal_action
                    payload = bytes(actions)
                if self._perform(operation, row["id"], payload):
                    actions.clear()
        elif command == "clear":
            actions.clear(); draft["error"] = ""
        elif command == "undo":
            if actions: actions.pop()
            draft["error"] = ""
        else:
            if len(actions) >= 8: return
            if command in DIRECTIONS: code = DIRECTIONS.index(command)
            elif command == "search": code = 4
            elif command == "take": code = 5
            elif command.startswith("answer ") and command[7:] in DIRECTIONS:
                code = 6 + DIRECTIONS.index(command[7:])
            else: return
            proposed = actions + [code]
            try:
                # Only records visited rooms in local SQLite. No KISS/Ragtime TX.
                self._engine().preview_wayfarer(row["id"], ", ".join(ACTION_NAMES[i] for i in proposed))
            except ValueError as exc:
                draft["error"] = str(exc)
            else:
                actions.append(code)
                draft["error"] = ""
        self.plugin.refresh(tab)

    def _paint_uno(self, canvas, row, tab):
        """UNO table with layout based on *actual* native canvas dimensions.

        The old 560-pixel composition squashed all vertical coordinates on
        short Ragtime tabs, left cards unreadable and clipped opponent labels.
        This layout places every card/action in a real on-screen rectangle.
        """
        view=row["view"]
        data=view["uno"]
        me=getattr(self.plugin,"call","")
        own=next((seat for seat in data["hands"] if seat["player"]==me),None)
        can_play=(own is not None and row.get("status")=="active"
                  and not row.get("pending_action") and not row.get("resync_pending")
                  and row.get("current_player")==me and self._engine().tx_enabled
                  and not row.get("_replay"))
        w,h=canvas.width,canvas.height
        colors={"red":"#da4651","yellow":"#eecb42","green":"#36a879",
                "blue":"#418edd","wild":"#7057ac"}
        ink={"yellow":"#25293b"}
        short=h < 450
        very_short=h < 390
        margin=16
        rects=[]

        def text(x,y,value,size=11,color="#e4f0f5",*,bold=False,anchor=None):
            canvas.font(size,bold=bold)
            canvas.text_colour(color)
            if anchor is None:
                canvas.text(x,y,str(value))
            else:
                canvas.text(x,y,str(value),anchor=anchor)

        def face(card):
            return {"Reverse":"↺","Skip":"⊘","WILD":"★"}.get(card["face"],card["face"])

        def draw_card(x,y,cw,ch,card,*,playable=False):
            color=card["color"]
            canvas.brush(colors.get(color,colors["wild"]))
            canvas.pen("#ffecb0" if playable else "#415263",2 if playable else 1)
            canvas.rect(x,y,cw,ch,radius=max(4,min(9,ch*.13)))
            if cw>=30 and ch>=33:
                marker="W" if color=="wild" else color[0].upper()
                text(x+6,y+4,marker,8,ink.get(color,"#ffffff"),bold=True)
            label=face(card)
            size=(22 if len(label)==1 else 18 if len(label)==2 else 13)
            size=min(size,max(10,int(cw*.51)),max(10,int(ch*.52)))
            text(x+cw/2,y+ch*.53,label,size,ink.get(color,"#fff9eb"),bold=True,anchor="c")
            if playable and ch>=49:
                canvas.brush("#ffefd0");canvas.pen(None)
                canvas.circle(x+cw-8,y+ch-8,2.5)

        # Table base and a small header keep vertical room for real cards.
        canvas.brush("#0c2437");canvas.pen("#466a88",1.5)
        canvas.rect(12,139,max(90,w-24),max(34,h-149),radius=13)
        text(w/2,151,"UNO  ·  COLOR CLASH",15 if w>=340 else 13,"#ffdc79",bold=True,anchor="c")

        opponents=[seat for seat in data["hands"] if seat["player"]!=me]
        opp_top=160 if very_short else 167 if short else 177
        opp_height=23 if very_short else 35 if short else 54
        count=len(opponents)
        gap=6
        opp_w=max(45,(w-2*margin-(count-1)*gap)/max(1,count))
        for index,seat in enumerate(opponents):
            x=margin+index*(opp_w+gap)
            canvas.brush("#162e43");canvas.pen("#43607a",1)
            canvas.rect(x,opp_top,opp_w,opp_height,radius=7)
            name=_arcade_fit(seat["player"],opp_w-15,11,bold=True)
            text(x+7,opp_top+(2 if very_short else 4),name,
                 9 if very_short else 10,"#ffebbf",bold=True)
            count_label=("UNO!" if seat["uno"] else "▧ "*min(3,seat["count"])+str(seat["count"])+" cards")
            text(x+7,opp_top+(13 if very_short else 21),
                 _arcade_fit(count_label,opp_w-14,8 if very_short else 10),
                 8 if very_short else 10,
                 "#ffcb77" if seat["uno"] else "#bdd2e6")
            if opp_height>40:
                text(x+7,opp_top+38,"HAND HIDDEN",9,"#8ca9bc")

        top_y=opp_top+opp_height+(3 if very_short else 7)
        top_h=29 if very_short else 50 if short else 89
        center_w=43 if very_short else 49 if short else 74
        center_x=(w-center_w)/2
        card_y=top_y+2
        card_h=top_h-4
        # Discard card uses a readable face, never full words in the center.
        draw_card(center_x,card_y,center_w,card_h,data["top"])
        text(max(margin+5,center_x-8),top_y+1,"DISCARD",9,"#a9c2d5",bold=True,anchor="ne")
        left_width=max(36,center_x-margin-12)
        text(margin+7,top_y+(2 if very_short else 9),"DRAW PILE",
             8 if very_short else 10,"#b8cedd",bold=True)
        text(margin+7,top_y+(15 if very_short else 23),str(data["deck_count"])+" left",
             10 if very_short else 12,"#fff1c9",bold=True)
        color_name=data["color"].upper()
        right_start=center_x+center_w+8
        right_width=max(38,w-margin-right_start-5)
        text(right_start+3,top_y+(2 if very_short else 5),"ACTIVE COLOR",
             8 if very_short else 9,"#b8cedd",bold=True)
        canvas.brush(colors[data["color"].lower()]);canvas.pen(None)
        color_y=top_y+(15 if very_short else 20)
        canvas.rect(right_start+3,color_y,min(right_width-6,7),10 if very_short else 14,radius=2)
        text(right_start+15,color_y,_arcade_fit(color_name,max(25,right_width-18),11,bold=True),
             9 if very_short else 11,"#fff7dc",bold=True)
        if not short:
            text(w/2,top_y+top_h+4,
                 "↻ CLOCKWISE" if data["direction"]==1 else "↺ REVERSED",
                 10,"#bfd6e6",anchor="c")

        if not own:
            text(w/2,top_y+top_h+26,"WATCHING · ALL HANDS FACE-DOWN",11,
                 "#e1edf9",anchor="c")
            rects=[]
        else:
            hand_title_y=top_y+top_h+(3 if very_short else 9 if short else 29)
            action_h=25 if very_short else 29 if short else 34
            action_y=h-action_h-12
            card_y=hand_title_y+(14 if very_short else 17)
            # Never hide the drawn hand or RF control off the bottom of the
            # canvas, and never overlap the pager with card hitboxes.
            height_available=max(9,action_y-card_y-7)
            card_h=min(82,height_available)
            max_per_page=4 if w<310 else 5 if w<350 else 6
            count_cards=own["count"]
            pages=max(1,(count_cards+max_per_page-1)//max_per_page)
            page=min(max(0,self.uno_pages.get(tab,0)),pages-1)
            self.uno_pages[tab]=page
            items=own["cards"][page*max_per_page:(page+1)*max_per_page]
            page_info=f"{page+1}/{pages}" if pages>1 else ""
            hand_caption=("HAND" if w<340 else "YOUR HAND")
            text(margin+5,hand_title_y,hand_caption+"  ·  "+
                 ("UNO!" if own["uno"] else f"{count_cards} CARDS"),
                 11,"#ffe6a3",bold=True)
            if pages>1:
                # Paged cards, but every page selection is entirely local.
                if page:
                    text(w-143,hand_title_y,"◀",13,"#ffdf94",bold=True,anchor="c")
                    rects.append((w-166,hand_title_y-8,43,20,("prev",0)))
                text(w-85,hand_title_y,page_info,10,"#b9d7e9",bold=True,anchor="c")
                if page<pages-1:
                    text(w-32,hand_title_y,"NEXT ▶",10,"#ffdf94",bold=True,anchor="c")
                    rects.append((w-66,hand_title_y-8,64,20,("next",0)))
            gap=5
            max_card_w=66
            card_w=min(max_card_w,(w-2*margin-(len(items)-1)*gap)/max(1,len(items)))
            start_x=(w-(len(items)*card_w+(len(items)-1)*gap))/2
            for index,card in enumerate(items):
                x=start_x+index*(card_w+gap)
                clickable=bool(can_play and card["playable"] and card_h>=15)
                draw_card(x,card_y,card_w,card_h,card,playable=clickable)
                if clickable:
                    cmd="wild" if card["color"]=="wild" else "play"
                    rects.append((x,card_y,card_w,card_h,(cmd,card["card_id"])))
            if data["phase"]=="winner":
                text(w/2,action_y+action_h/2,
                     str(view.get("winner") or "PLAYER")+" WINS UNO!",13,"#ffe58e",
                     bold=True,anchor="c")
            else:
                chosen=self.uno_wild_choices.get(tab)
                selected=next((card for card in own["cards"] if card["card_id"]==chosen
                               and card["color"]=="wild"),None)
                if selected and can_play:
                    options=data["colors"]
                    gap=4
                    bw=(w-2*margin-3*gap)/4
                    text(w/2,action_y-11,"CHOOSE WILD COLOR",9,"#fff1c4",bold=True,anchor="c")
                    for ci,color in enumerate(options):
                        x=margin+ci*(bw+gap)
                        canvas.brush(colors[color]);canvas.pen("#ffefbe",1)
                        canvas.rect(x,action_y,bw,action_h,radius=5)
                        text(x+bw/2,action_y+action_h/2,color.upper(),9 if bw<75 else 10,
                             ink.get(color,"#fff8e7"),bold=True,anchor="c")
                        rects.append((x,action_y,bw,action_h,("color",ci)))
                elif can_play:
                    draw_w=min(200,max(90,w-2*margin))
                    x=(w-draw_w)/2
                    canvas.brush("#eed08d");canvas.pen("#fff3c9",1)
                    canvas.rect(x,action_y,draw_w,action_h,radius=7)
                    text(w/2,action_y+action_h/2,"⬇ DRAW & PASS  📡",12,
                         "#102b3b",bold=True,anchor="c")
                    rects.append((x,action_y,draw_w,action_h,("draw",255)))
                else:
                    text(w/2,action_y+action_h/2,
                         "WAITING FOR "+str(row.get("current_player") or "THE NEXT PLAYER"),
                         10,"#bfcedd",bold=True,anchor="c")
        self.hitboxes[tab]=dict(kind="uno",sid=row["id"],
                                revision=row.get("revision"),rects=rects)

    def _paint_poker(self, canvas, row, tab):
        """Paint the native felt table; show only this station's card faces."""
        view=row["view"];data=view["poker"]
        mine=getattr(self.plugin,"call","")
        own=next((hand for hand in data["hands"] if hand["player"]==mine),None)
        selected=self.poker_discards.setdefault(tab,set())
        selected.intersection_update(range(5))
        if len(selected)>3:selected.clear()
        active=(own is not None and row.get("status")=="active"
                and not row.get("pending_action") and not row.get("resync_pending")
                and row.get("current_player")==mine and self._engine().tx_enabled)
        can_draw=active and data["phase"]=="draw"
        w,actual_h=canvas.width,canvas.height
        h=max(actual_h,560)
        scale=max(0.05,(actual_h-105)/(h-105))
        def sy(y): return 105+(y-105)*scale
        def rect(x,y,width,height,**kwargs):
            canvas.rect(x,sy(y),width,height*scale,**kwargs)
        def label(x,y,text,**kwargs):
            canvas.text(x,sy(y),text,**kwargs)
        def font(size,**kwargs):
            canvas.font(max(7,round(size*max(0.62,scale))),**kwargs)
        canvas.brush("#0b4b3b");canvas.pen("#c79a50",2)
        rect(14,105,w-28,max(80,h-118),radius=32)
        canvas.text_colour("#f4d38e");font(11,bold=True)
        label(w/2,125,"♠  ♥  THE CARD ROOM  ♦  ♣",anchor="c")
        canvas.text_colour("#fff4dc");font(22,bold=True)
        label(w/2,154,{"holdem":"TEXAS HOLD'EM","omaha":"OMAHA","draw":"FIVE-CARD DRAW"}.get(
            data.get("variant","draw")),anchor="c")
        canvas.text_colour("#cde3d2");font(11)
        status="SHOWDOWN" if data["phase"]=="showdown" else (
            "YOUR DRAW" if row.get("current_player")==mine else
            str(row.get("current_player") or "DRAW ROUND")+" IS DRAWING")
        rects=[]
        if "hand" in data:
            label(w/2,171,data["phase"].upper()+" · "+data["match_status"],anchor="c")
            label(w/2,184,data["stack_status"],anchor="c")
        else:
            label(w/2,175,status+"  ·  "+str(data["deck_count"])+" IN THE DECK",anchor="c")
        opponents=[(i,hand) for i,hand in enumerate(data["hands"]) if hand["player"]!=mine]
        if opponents:
            seat_w=min(205,(w-50)/len(opponents))
            total=seat_w*len(opponents)+12*(len(opponents)-1)
            left=(w-total)/2
            for n,(index,hand) in enumerate(opponents):
                x=left+n*(seat_w+12);y=190
                canvas.brush("#123f34");canvas.pen("#729b7f",1)
                rect(x,y,seat_w,87,radius=11)
                canvas.text_colour("#fff0d0");font(12,bold=True)
                label(x+seat_w/2,y+16,hand["player"],anchor="c")
                back_w=min(24,(seat_w-22)/max(1,hand["count"]))
                gap=3;all_w=hand["count"]*back_w+(hand["count"]-1)*gap
                start=x+(seat_w-all_w)/2
                for j in range(hand["count"]):
                    bx=start+j*(back_w+gap)
                    canvas.brush("#203d75");canvas.pen("#e3c17d",1)
                    rect(bx,y+26,back_w,35,radius=4)
                    canvas.text_colour("#f5d58f");font(10,bold=True)
                    label(bx+back_w/2,y+43,"✦",anchor="c")
                progress=("DONE" if data["phase"]=="showdown" or index<data["turn_index"]
                          else "AT THE TABLE" if index==data["turn_index"] else "ON DECK")
                canvas.text_colour("#c6dfd0");font(9)
                label(x+seat_w/2,y+75,progress+"  ·  HAND HIDDEN",anchor="c")
        if data.get("variant"):
            canvas.text_colour("#ffe3a1");font(10,bold=True)
            board_faces=[card["value"]+card["suit"] for card in data.get("board",[])]
            display=" · ".join(board_faces+["◆"]*(5-len(board_faces)))
            label(w/2,296,data["street"].upper()+"  ·  "+display,anchor="c")
        if own:
            canvas.text_colour("#ffe2a1");font(12,bold=True)
            label(w/2,320 if data.get("variant") else 300,"YOUR HAND  ·  "+own["hand_name"].upper()+("  ·  TAP UP TO THREE TO DISCARD" if data["phase"]=="draw" else ""),anchor="c")
            gap=8;card_w=min(64,(w-58-4*gap)/5);card_h=min(82,max(60,h-390))
            count=len(own["cards"])
            total=count*card_w+(count-1)*gap;left=(w-total)/2
            y=336 if data.get("variant") else 315
            for i,card in enumerate(own["cards"]):
                x=left+i*(card_w+gap)
                canvas.brush("#fff0c8" if i in selected else "#fffaf0")
                canvas.pen("#ffce65" if i in selected else "#d8cdb6",3 if i in selected else 1)
                rect(x,y,card_w,card_h,radius=8)
                color="#c73548" if card["color"]=="red" else "#18212b"
                canvas.text_colour(color);font(14,bold=True)
                label(x+8,y+18,card["value"])
                font(25,bold=True)
                label(x+card_w/2,y+card_h/2,card["suit"],anchor="c")
                font(14,bold=True)
                label(x+card_w-8,y+card_h-9,card["value"],anchor="c")
                if i in selected:
                    canvas.text_colour("#875313");font(8,bold=True)
                    label(x+card_w/2,y+card_h-20,"DISCARD",anchor="c")
                if can_draw:rects.append((x,y,card_w,card_h,("toggle",i)))
            canvas.text_colour("#d5e9d9");font(10)
            if data["phase"]=="draw":
                label(w/2,y+card_h+17,str(len(selected))+" selected · "+str(5-len(selected))+" staying",anchor="c")
            if can_draw:
                button_y=y+card_h+29;button_h=30;button_gap=10
                button_w=min(150,(w-48-button_gap)/2)
                total=2*button_w+button_gap;start=(w-total)/2
                mask=sum(1<<i for i in selected)
                def paint_action(x,caption,primary):
                    canvas.brush(ARCADE["mint"] if primary else "#1b2940")
                    canvas.pen("#c2fff1" if primary else ARCADE["violet"],1)
                    rect(x,button_y,button_w,button_h,radius=8)
                    canvas.text_colour(ARCADE["surface"] if primary else ARCADE["text"])
                    font(12,bold=True)
                    label(x+button_w/2,button_y+button_h/2,caption,anchor="c")
                if selected:
                    paint_action(start,"DRAW "+str(len(selected)),True)
                    rects.append((start,button_y,button_w,button_h,("draw",mask)))
                paint_action(start+button_w+button_gap,"STAND PAT",False)
                rects.append((start+button_w+button_gap,button_y,button_w,button_h,("stand",0)))
        else:
            canvas.text_colour("#d5e9d9");font(12)
            label(w/2,310,"SPECTATING  ·  ALL HANDS FACE-DOWN",anchor="c")
        if data.get("controls"):
            options=data["controls"]
            columns=min(len(options),3)
            width=min(145,(w-44-(columns-1)*6)/columns)
            rows=(len(options)+columns-1)//columns
            # Tournament action rows replace draw controls. Setup options sit
            # below the existing quick-hand actions when height permits.
            top=h-36-rows*32
            if "hand" not in data:
                top=max(top,435)
            for k,choice in enumerate(options):
                x=(w-(columns*width+(columns-1)*6))/2+(k%columns)*(width+6)
                y=top+(k//columns)*32
                canvas.brush("#e8bb66" if active else "#345649");canvas.pen("#b9a575",1)
                rect(x,y,width,29,radius=6)
                canvas.text_colour("#172c26" if active else "#d5e9d9");font(10,bold=True)
                label(x+width/2,y+14,choice["label"],anchor="c")
                if active:rects.append((x,y,width,29,("option",choice["action"][0])))
        if data.get("hand_result"):
            canvas.text_colour("#ffe7aa");font(11,bold=True)
            label(w/2,286,data["hand_result"],anchor="c")
        if data["phase"]=="showdown":
            result=(str(view.get("winner"))+(" WINS THE MATCH!" if "hand" in data else " TAKES THE HAND!") if view.get("winner") else "SPLIT HAND · IT'S A TIE")
            canvas.text_colour("#ffe7aa");font(18,bold=True)
            label(w/2,h-34,result,anchor="c")
        elif "hand" not in data:
            canvas.text_colour("#c6dfd0");font(9)
            label(w/2,h-25,"QUICK HAND OR TOURNAMENT",anchor="c")
        rects=[(x,sy(y),width,height*scale,action) for x,y,width,height,action in rects]
        self.hitboxes[tab]=dict(kind="poker",sid=row["id"],revision=row.get("revision"),rects=rects)

    def _paint_dots(self,canvas,row,tab):
        """Only dots and thin lines, with unclaimed edges gray until drawn."""
        view=row.get("view") or {}
        w,h=canvas.width,canvas.height
        step=max(22,min(85,(w-76)/3,(h-195)/3))
        ox=(w-3*step)/2
        oy=max(160,(h-3*step)/2+35)
        palette=("#667786",ARCADE["mint"],ARCADE["amber"],ARCADE["violet"],"#71b9ff")
        available=(row["status"]=="active" and row.get("current_player")==self.plugin.call
                   and not row.get("pending_action") and not row.get("resync_pending")
                   and tab not in self.replays and not self._engine().observer_mode
                   and self._engine().tx_enabled)
        rects=[]
        for c in view.get("cells",[]):
            r,co=c["row"],c["col"]
            if (r+co)%2!=1:continue
            horizontal=r%2==0
            owner=int(c.get("owner") or 0)
            color=palette[owner]
            canvas.pen(color, 5 if owner else 2.8,cap="round")
            if horizontal:
                x=ox+(co//2)*step
                y=oy+(r//2)*step
                canvas.line(x+8,y,x+step-8,y)
                rect=(x+6,y-13,step-12,26,c.get("action"))
            else:
                x=ox+(co//2)*step
                y=oy+(r//2)*step
                canvas.line(x,y+8,x,y+step-8)
                rect=(x-13,y+6,26,step-12,c.get("action"))
            if available and c.get("action") is not None:
                rects.append(rect)
        canvas.pen(None);canvas.brush("#e0e9f3")
        for r in range(4):
            for c in range(4):
                canvas.circle(ox+c*step,oy+r*step,6)
        for i,line in enumerate(view.get("lines",[])[:4]):
            canvas.font(11,bold=False);canvas.text_colour(ARCADE["text"])
            canvas.text(23,136+i*14,_arcade_fit(line,max(70,w-48),11))
        _arcade_eyebrow(canvas,24,h-24,
            "DRAW A GRAY LINE · CLOSE A BOX TO SCORE" if available else
            "GRAY = AVAILABLE · COLORS = DRAWN",width=w-48)
        self.hitboxes[tab]=dict(kind="table-game",sid=row["id"],
                                revision=row.get("revision"),rects=rects)

    def _paint_table_game(self, canvas, row, tab):
        if row.get("game_id")==14:
            return self._paint_dots(canvas,row,tab)
        if row.get("game_id")==15:
            return self._paint_uno(canvas,row,tab)
        if row.get("game_id")==16:
            return self._paint_poker(canvas,row,tab)
        view = row["view"]
        colors = (ARCADE["muted"], ARCADE["mint"], ARCADE["amber"], ARCADE["violet"], "#55adff")
        y = 132
        canvas.font(13)
        for line in view["lines"]:
            canvas.text_colour(ARCADE["text"])
            limit = max(15, int((canvas.width - 40) / 7))
            import textwrap
            for part in textwrap.wrap(line, limit):
                canvas.text(20, y, part); y += 17
        rects = []
        cells = view.get("cells", [])
        if cells:
            cols = 1 + max(c["col"] for c in cells)
            rows = 1 + max(c["row"] for c in cells)
            step = min(44, (canvas.width-40)/cols, (canvas.height-y-15)/rows)
            if step >= 12:
                for c in cells:
                    x = (canvas.width-cols*step)/2+c["col"]*step
                    cy = y+c["row"]*step
                    canvas.brush(ARCADE["raised"]); canvas.pen(None)
                    canvas.rect(x+1,cy+1,step-2,step-2,radius=4)
                    canvas.text_colour(colors[c.get("owner",0)])
                    canvas.font(max(10,int(step*.55)),bold=True)
                    canvas.text(x+step/2,cy+step/2,c["label"],anchor="c")
                    if c.get("action") is not None:
                        rects.append((x,cy,step,step,c["action"]))
        else:
            cols = max(1,min(3,int(canvas.width/155)))
            w = (canvas.width-40)/cols
            for i,c in enumerate(view["choices"]):
                x = 20+(i%cols)*w; cy = y+(i//cols)*29
                canvas.brush(ARCADE["raised"]); canvas.pen(ARCADE["muted"],1)
                canvas.rect(x+2,cy+2,w-4,25,radius=4)
                canvas.text_colour(ARCADE["text"]); canvas.font(11)
                canvas.text(x+8,cy+6,c["label"][:max(12,int(w/6)-2)])
                rects.append((x,cy,w,29,c["action"]))
        self.hitboxes[tab] = dict(kind="table-game",sid=row["id"],revision=row.get("revision"),rects=rects)

    def _paint_grid(self, canvas, row, tab, game):
        view = row.get("view") or {}
        columns, rows = view.get("width"), view.get("height")
        if not isinstance(columns, int) or not isinstance(rows, int):
            return
        geometry = grid_geometry(canvas.width,
                                 canvas.height - (85 if row.get("_replay") else 0),
                                 columns, rows)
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
        # Draw only the delta as translucent preview. Existing pieces
        # remain completely solid and the authoritative board stays intact.
        predicted = (row.get("provisional_view") or {}).get("cells")
        if predicted and len(predicted) == len(cells):
            for index, (old, new) in enumerate(zip(cells, predicted)):
                if old == new or new not in ("X", "O"):
                    continue
                r, c = divmod(index, columns)
                x, y = ox + c * cell, oy + r * cell
                canvas.pen("#00f5c47e" if new == "X" else "#fbbf247e",
                           max(3, cell * 0.085), cap="round")
                if new == "X":
                    inset = cell * 0.28
                    canvas.line(x + inset, y + inset, x + cell - inset, y + cell - inset)
                    canvas.line(x + cell - inset, y + inset, x + inset, y + cell - inset)
                else:
                    canvas.brush(None)
                    canvas.circle(x + cell / 2, y + cell / 2, cell * 0.25)
        canvas.text_colour(ARCADE["muted"])
        canvas.font(15)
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
        if height < 330:
            self.hitboxes.pop(tab, None)
            if height > HEX_GUIDE_Y + 16:
                canvas.text_colour(ARCADE["muted"])
                canvas.font(15)
                canvas.text(24, HEX_GUIDE_Y,
                            _arcade_fit("Expand the game area to see the Nim piles.",
                                        width - 48, 15))
            return
        margin, top, bottom = 44, 183, height - (145 if row.get("_replay") else 58)
        col_w = max(1, (width - 2 * margin) / 4)
        max_pile = max(1, max(piles))
        gap = min(25.0, max(12.0, (bottom - top) / (max_pile + 1)))
        radius = min(13.0, col_w * 0.17, gap * 0.34)
        rects = []
        selected = None if row.get("_replay") else self.nim_pile.get(tab)
        predicted = (row.get("provisional_view") or {}).get("piles", [])
        for index, count in enumerate(piles):
            cx = margin + col_w * (index + 0.5)
            rects.append((cx - col_w * 0.43, top - 16, col_w * 0.86, bottom - top + 38))
            canvas.text_colour(ARCADE["text"])
            canvas.font(15, bold=True)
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
                if len(predicted) == len(piles) and stone >= predicted[index]:
                    # A disappearing stone is only faded while unconfirmed.
                    canvas.brush("#070b12a3")
                    canvas.pen("#fbbf247e", 1.5)
                    canvas.circle(cx, cy, radius)
            canvas.text_colour(ARCADE["muted"])
            canvas.font(13)
            count_text = "%d → %d pending" % (count, predicted[index]) if (
                len(predicted) == len(piles) and count != predicted[index]) else "%d stones" % count
            canvas.text_colour(ARCADE["amber"] if "pending" in count_text else ARCADE["muted"])
            canvas.text(cx, bottom + 17,
                        _arcade_fit(count_text, col_w * 0.91, 13), anchor="n")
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
                HEX_GUIDE_Y,
                "Pile %d selected  ·  Choose how many stones to take below"
                % (selected + 1),
                anchor="n",
            )
        else:
            canvas.text_colour(ARCADE["muted"])
            canvas.font(15)
            canvas.text(width / 2, HEX_GUIDE_Y, "Select a pile to make your move", anchor="n")

    def _paint_hex(self, canvas, row, tab):
        view = row.get("view") or {}
        cells = view.get("cells", [])
        centres, radius = hex_geometry(canvas.width,
                                       canvas.height - (85 if row.get("_replay") else 0), cells)
        if not centres:
            # A short canvas can show the heading and banner, but not safely
            # accommodate a clickable hex board. Avoid stale click targets.
            self.hitboxes.pop(tab, None)
            if canvas.height > HEX_GUIDE_Y + 16:
                canvas.text_colour(ARCADE["muted"])
                canvas.font(15)
                canvas.text(24, HEX_GUIDE_Y,
                            _arcade_fit("Expand the game area to see the Hexxagon board.",
                                        canvas.width - 48, 15))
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
        canvas.font(15)
        guide = "You %s · Opponent %s · Select a piece, then a highlighted destination" % (
            scores.get(self.plugin.call, 0),
            sum(scores.values()) - scores.get(self.plugin.call, 0),
        )
        canvas.text(24, HEX_GUIDE_Y,
                    _arcade_fit(guide, canvas.width - 48, 15))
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
        projected = {c["id"]: c for c in (row.get("provisional_view") or {}).get("cells", [])}
        if projected:
            for cell in cells:
                future = projected.get(cell["id"])
                if future is None or cell.get("owner") == future.get("owner"):
                    continue
                cx, cy = centres[cell["id"]]
                colour = "#00f5c471" if future.get("owner") == mine else "#b9a8fc71"
                canvas.brush(colour)
                canvas.pen("#fbbf2499", 2)
                canvas.polygon([
                    (cx + radius * cos(pi / 6 + i * pi / 3),
                     cy + radius * sin(pi / 6 + i * pi / 3)) for i in range(6)
                ])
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
        canvas.rect(24, y, max(120, canvas.width - 48),
                    235 if canvas.height >= y + 239 else 180, radius=10)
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
            "SPECIALIZED GAME CONTROLS  ·  RADIO ARCADE",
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
        self._canvas_button(
            canvas, "game:" + str(row["id"]), "full", "OPEN FULL GAME",
            42, y + 181, min(196, canvas.width - 84), 39, sid=row["id"],
        )
        if canvas.width >= 470:
            self._canvas_button(
                canvas, "game:" + str(row["id"]), "web", "OPEN IN BROWSER",
                254, y + 181, min(196, canvas.width - 274), 39,
                variant="secondary", sid=row["id"],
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

    def stage_world_region(self, tab, region, role):
        """Explicit Globus right-click selection; no RF until a commit action.

        Unlike tap-to-toggle, right-clicking the same mark must never erase
        the selection. Role checks mirror the existing native-map selection.
        """
        if (role not in ("selected", "source", "target") or not tab.startswith("game:")
                or tab not in self.opened or tab in self.replays):
            return False
        row = self._session(tab[5:])
        if (not row or row.get("game_id") != 17 or row.get("status") != "active"
                or row.get("current_player") != self.plugin.call
                or row.get("pending_action") or row.get("resync_pending")):
            return False
        view = row.get("view") or {}
        regions = view.get("regions") or ()
        if type(region) is not int or not 0 <= region < len(regions):
            return False
        key = (row["id"], row.get("revision"))
        plan = self.world_plan.get(tab)
        if not plan or plan.get("key") != key:
            plan = {"key": key, "selected": None, "source": None, "target": None, "alloc": {}}
            self.world_plan[tab] = plan
        current = regions[region]
        seat = view["turn_seat"]
        phase = view["phase"]
        if role == "source":
            if (phase not in ("attack", "fortify") or current["owner"] != seat
                    or current["armies"] <= 1):
                return False
            plan["source"] = region
            plan["target"] = None
        elif role == "target":
            source = plan.get("source")
            if source is None or source == region:
                return False
            if phase == "attack":
                if current["owner"] == seat or region not in regions[source]["neighbors"]:
                    return False
            elif phase == "fortify":
                if current["owner"] != seat:
                    return False
                if view.get("rules") == "classic":
                    if region not in regions[source]["neighbors"]:
                        return False
                else:
                    reachable = {source}
                    queue = [source]
                    while queue:
                        from_region = queue.pop()
                        for neighbor in regions[from_region]["neighbors"]:
                            if neighbor not in reachable and regions[neighbor]["owner"] == seat:
                                reachable.add(neighbor)
                                queue.append(neighbor)
                    if region not in reachable:
                        return False
            else:
                return False
            plan["target"] = region
        plan["selected"] = region
        self.plugin.refresh(tab)
        self.bridge.world_globus.refresh_focus()
        return True

    def select_world_region(self, tab, region):
        """Select an existing World Conquest territory, with NO radio traffic."""
        if not tab.startswith("game:") or tab not in self.opened or tab in self.replays:
            return False
        row = self._session(tab[5:])
        if (not row or row.get("game_id") != 17 or row.get("status") != "active"
                or row.get("current_player") != self.plugin.call
                or row.get("pending_action") or row.get("resync_pending")):
            return False
        view = row.get("view") or {}
        if type(region) is not int or not 0 <= region < len(view.get("regions", ())):
            return False
        key = (row["id"], row.get("revision"))
        plan = self.world_plan.get(tab)
        if not plan or plan.get("key") != key:
            plan = {"key": key, "selected": None, "source": None, "target": None, "alloc": {}}
            self.world_plan[tab] = plan
        r = view["regions"][region]
        if plan["selected"] == region:
            plan["selected"] = None
            if plan["source"] == region:
                plan["source"] = None
                plan["target"] = None
            elif plan["target"] == region:
                plan["target"] = None
        else:
            plan["selected"] = region
            seat = view["turn_seat"]
            if view["phase"] == "attack":
                if r["owner"] == seat and r["armies"] > 1:
                    plan["source"] = region
                    plan["target"] = None
                elif (plan["source"] is not None
                      and region in view["regions"][plan["source"]]["neighbors"]
                      and r["owner"] != seat):
                    plan["target"] = region
            elif view["phase"] == "fortify" and r["owner"] == seat:
                if (plan["source"] is None or
                        view["regions"][plan["source"]]["armies"] < 2):
                    plan["source"] = region
                    plan["target"] = None
                elif plan["source"] != region:
                    plan["target"] = region
        self.plugin.refresh(tab)
        self.bridge.world_globus.refresh_focus()
        return True

    def pointer(self, e):
        if e.tab not in self.opened or e.tab.startswith("watch:"):
            return
        if e.what in ("move", "leave"):
            hovered = (self._canvas_target(e.tab, e.x, e.y)
                       if e.what == "move" else None)
            new_id = hovered["id"] if hovered else None
            if self.action_hover.get(e.tab) != new_id:
                self.action_hover[e.tab] = new_id
                self.plugin.refresh(e.tab)
            if e.what == "leave":
                self.action_pressed.pop(e.tab, None)
            return
        if e.button != "left":
            return
        target = self._canvas_target(e.tab, e.x, e.y)
        if e.what == "up":
            pressed = self.action_pressed.pop(e.tab, None)
            if pressed and target and target["id"] == pressed:
                self._activate_canvas_action(e.tab, target)
            return
        if e.what != "down":
            return
        if target:
            self.action_pressed[e.tab] = target["id"]
            self.action_focus[e.tab] = target["id"]
            self.plugin.refresh(e.tab)
            return
        self.action_pressed.pop(e.tab, None)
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
        if e.tab in self.replays:
            return
        hit = self.hitboxes.get(e.tab)
        if not hit:
            return
        row = self._session_for_hit(e.tab, hit)
        if row is None:
            return
        game = self._engine().registry.by_id(row["game_id"]).key
        if hit["kind"] == "world-conquest":
            for x,y,w,h,action in hit["controls"]:
                if x <= e.x < x+w and y <= e.y < y+h:
                    self._world_action(e.tab,hit,row,action)
                    return
            # The native canvas and Globus feed the SAME local selection path.
            for region, pts in reversed(hit["polygons"]):
                if _world_inside(pts, e.x, e.y):
                    self.select_world_region(e.tab, region)
                    return
        elif hit["kind"] == "wayfarer":
            for x,y,w,h,command in hit["rects"]:
                if x <= e.x < x+w and y <= e.y < y+h:
                    self._wayfarer_action(e.tab, row, command)
                    return
        elif hit["kind"] == "uno":
            for x,y,w,h,action in hit["rects"]:
                if x<=e.x<x+w and y<=e.y<y+h:
                    kind,value=action
                    if kind=="prev":
                        self.uno_pages[e.tab]=max(0,self.uno_pages.get(e.tab,0)-1)
                        self.plugin.refresh(e.tab)
                    elif kind=="next":
                        self.uno_pages[e.tab]=self.uno_pages.get(e.tab,0)+1
                        self.plugin.refresh(e.tab)
                    elif kind=="wild":
                        self.uno_wild_choices[e.tab]=value
                        self.plugin.refresh(e.tab)
                    elif kind=="color":
                        wild=self.uno_wild_choices.pop(e.tab,None)
                        if wild is not None:
                            self._perform(self._engine().legal_action,hit["sid"],bytes([wild,value]))
                    elif kind=="play":
                        self.uno_wild_choices.pop(e.tab,None)
                        self._perform(self._engine().legal_action,hit["sid"],bytes([value]))
                    elif kind=="draw":
                        self.uno_wild_choices.pop(e.tab,None)
                        self._perform(self._engine().legal_action,hit["sid"],bytes([255]))
                    return
        elif hit["kind"] == "poker":
            for x,y,w,h,action in hit["rects"]:
                if x <= e.x < x+w and y <= e.y < y+h:
                    kind,value=action
                    if kind=="toggle":
                        selected=self.poker_discards.setdefault(e.tab,set())
                        if value in selected:selected.remove(value)
                        elif len(selected)<3:selected.add(value)
                        else:
                            self._error("Three discards maximum")
                            return
                        self.plugin.refresh(e.tab)
                    elif kind in ("draw","option"):
                        self.poker_discards.pop(e.tab,None)
                        self._perform(self._engine().legal_action,hit["sid"],bytes([value]))
                    elif kind=="stand":
                        self.poker_discards.pop(e.tab,None)
                        self._perform(self._engine().legal_action,hit["sid"],bytes([0]))
                    return
        elif hit["kind"] == "table-game":
            for x,y,w,h,action in hit["rects"]:
                if x <= e.x < x+w and y <= e.y < y+h:
                    self._perform(self._engine().legal_action, hit["sid"], bytes(action))
                    return
        elif hit["kind"] == "grid":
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
        if tab == "arcade:geo":
            self.bridge.geo_challenge.stop()
        # Closing a tab is not the same as reading its messages. Preserve its
        # unread count so it is still visible when the table is reopened.
        self._forget(tab)
        self.poker_discards.pop(tab,None)
