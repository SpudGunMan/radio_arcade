"""Ragtime native tab + Globus click-to-guess for the local geography game."""
from __future__ import annotations

from .geo_challenge import GAME_ID, GAME_NAME, GeoChallenge, MODES, ROUNDS
from .ragtime_tabs import ARCADE, _arcade_panel, _arcade_fit, ui

TAB = "arcade:geo"
LAYER = "arcade-geo-guess"
LIVE_LAYER = "arcade-live-geo"


def _click_position(click):
    if isinstance(click, dict):
        return click.get("lat"), click.get("lon")
    return getattr(click, "lat", None), getattr(click, "lon", None)


class GeoChallengeRagtime:
    """Independent solo scene sharing only the scoreboard, never the radio."""

    def __init__(self, plugin, bridge):
        self.plugin, self.bridge = plugin, bridge
        self.game = None
        self.mode = "country"
        self.return_view = "scores"  # Restore the launcher that opened this solo tab.
        self._registered = False
        self._timer = None
        self.live_code = None
        self.live_selected = None
        self.bind()

    def available(self):
        return (bool(getattr(self.plugin, "has_globus", False))
                and all(callable(getattr(self.plugin, name, None)) for name in
                        ("on_globus_click", "globus_layer", "globus_remove", "globus_listen")))

    def bind(self):
        if not self._registered and callable(getattr(self.plugin, "on_globus_click", None)):
            self.plugin.on_globus_click(self.clicked)
            self._registered = True

    def _open(self, focus=True):
        if not self.bridge.tabs.available():
            return False
        self.bind()
        self.bridge.tabs._layout(TAB, self._layout(), focus=focus)
        self.plugin.refresh(TAB)
        return True

    def open(self):
        if TAB not in self.bridge.tabs.opened:
            self.return_view = self.bridge.tabs.lobby_view
        return self._open()

    def _challenge(self):
        engine = self.bridge.engine
        if not engine:
            return None
        return next((row for row in engine.arcade_solo_challenges()
                     if row["game_id"] == GAME_ID), None)

    def _layout(self):
        view=self.game.status() if self.game else {"phase":"menu"}
        phase=view["phase"]
        playing=phase=="question"
        revealed=phase=="feedback"
        finished=phase=="finished"
        challenge=self._challenge()
        best=challenge["personal_best"] if challenge else None
        side = [
            ui.label("SOLO GAME · NO RADIO TRANSMISSIONS"),
            ui.choice("geo-mode", [ui.option(mode,"%s · max %s"%(label,round(weight*1000)))
                                   for mode,(label,weight) in MODES.items()],
                      value=self.mode),
            ui.label("10 countries/entities per run · click the globe to answer."),
            ui.label("Higher difficulties allow a higher score ceiling."),
            ui.button("geo-start", "Play again" if self.game else "Start 10-round challenge",
                      enabled=self.available()),
        ]
        if not self.available():
            side += [ui.label("Requires Ragtime Globus support and Python SDK 1.8.0+."),
                     ui.label("The quiz doesn't open a second transmitter or radio session.")]
        if phase not in ("menu",):
            side += [
                ui.label("ROUND %s / %s · %s" % (view["round"],view["rounds"],view["difficulty"])),
                ui.label("FIND: " + view["prompt"]),
                ui.label("RUN POINTS: %d / %d" % (view["points"],view["rounds"]*100)),
            ]
        if playing:
            side += [ui.label("Rotate Globus, then click the country you think is correct."),
                     ui.button("geo-skip", "Skip this location (0 points)")]
        if revealed:
            result=view["feedback"]
            side += [ui.label("CORRECT: " + result["answer"]),
                     ui.label("%s km · %s s" % (
                         "Skipped" if result["distance_km"] is None else "%0.1f" % result["distance_km"],
                         result["elapsed_s"])),
                     ui.label("Accuracy %s%% · Speed %s%% · +%s points" % (
                         result["location"],result["speed"],result["points"])),
                     ui.button("geo-next", "View final score" if view["round"]==view["rounds"] else "Next location →")]
        if finished:
            side += [ui.label("FINISHED: %s / 1,000 ARCADE POINTS" % view["total"]),
                     ui.label("Run recorded; highest completed score is included in gossip." if view["saved"] else
                              "Could not save the score; see plugin log.")]
        if challenge:
            from .solo_scoreboard import solo_challenge_lines
            own_line, heard_line, target=solo_challenge_lines(challenge)
            side += [ui.label(own_line), ui.label(heard_line), ui.label(target)]
            if challenge.get("heard_best"):
                side.append(ui.label("Heard station scores are unverified claims."))
            if best:
                side.append(ui.label("YOUR BEST RUN: " +
                    str((best.get("metrics") or {}).get("difficulty", "Previous run"))))
        back_label = "← Game library" if self.return_view == "games" else (
            "← Radio Arcade" if self.return_view == "tables" else "← Scores")
        toolbar = [ui.button("geo-home", back_label),
                   ui.button("geo-new", "New run" if phase not in ("menu", "finished") else "Restart",
                             enabled=self.available()),
                   ui.stretch(), ui.label("GLOBUS · OFFLINE")]
        return {"title": "Globus Geography · Solo",
                "toolbar":toolbar,"side":side,"bottom":[],
                "status":"SOLO · ZERO RF · %s" % (
                    ("Round %d/%d"%(view["round"],view["rounds"])) if view.get("round") else "Choose difficulty"),
                "canvas":ui.canvas(background=ARCADE["bg"],hover=False,keys=False)}

    def _refresh(self):
        if TAB in self.bridge.tabs.opened and self.bridge.tabs.available():
            self.bridge.tabs._layout(TAB, self._layout(), focus=False)
            self.plugin.refresh(TAB)

    def control(self, control, value, what):
        if control == "geo-home":
            self.stop()
            self.plugin.close_tab(TAB)
            self.bridge.tabs._forget(TAB)
            self.bridge.tabs.lobby_view=self.return_view
            self.bridge.tabs.show_lobby()
            return
        if control == "geo-mode" and value in MODES:
            if not self.game or self.game.phase in ("menu", "finished"):
                self.mode=value
                self._refresh()
            return
        if control in ("geo-start", "geo-new"):
            if not self.available() or not self.bridge.engine:
                return
            try:
                self.stop_live_locations()
                self.stop()
                # Only one radio-free overlay at a time. This does not cancel,
                # finish or modify any World Conquest session or RF move.
                self.bridge.world_globus.disable()
                self.game=GeoChallenge(self.bridge.engine.store,self.plugin.call)
                self.game.start(self.mode)
                self.plugin.globus_layer(LAYER,"Globus Geography",[],clicks=True)
                self.plugin.globus_listen(True)
                self._tick()
            except (ValueError,RuntimeError,KeyError,TypeError,OSError) as exc:
                self.plugin.log("Globus geography start failed",str(exc))
                self.stop()
            self._refresh()
            return
        if not self.game:
            return
        try:
            if control == "geo-skip":
                self.game.skip()
                self._show_answer()
                self._stop_timer()
            elif control == "geo-next":
                self.game.next()
                if self.game.phase == "question":
                    self.plugin.globus_layer(LAYER,"Globus Geography",[],clicks=True)
                    self._tick()
                else:
                    self.plugin.globus_listen(False)
                    self.plugin.globus_remove(LAYER)
                    self._stop_timer()
                    self.bridge.tabs.changed(name="arcade_scores_updated")
        except (ValueError,RuntimeError,KeyError,TypeError,OSError) as exc:
            self.plugin.log("Globus geography action failed",str(exc))
        self._refresh()

    def open_live_locations(self,code,on_selection):
        """Optional four-marker Globus view; never sends RF on a map click.

        Existing solo and World Conquest Globus owners take precedence.
        Returns False on an older host (player can still answer A-D).
        """
        from .live_geography import map_points, PALETTE
        if not self.available() or self.game is not None or self.bridge.world_globus.session_id:
            return False
        points=map_points(code)
        if self.live_code and self.live_code != code:
            self.stop_live_locations()
        marks=[{"id":"live:"+row["letter"],"kind":"point",
                "at":{"lat":row["lat"],"lon":row["lon"]},
                "size":11,"colour":PALETTE[i],"label":row["letter"],
                "tip":"Arcade Live location "+row["letter"]}
               for i,row in enumerate(points)]
        try:
            self.plugin.globus_layer(LIVE_LAYER,'Live Geography A-D',marks,clicks=True)
            self.plugin.globus_listen(True)
            self.live_code=code
            self.live_selected=on_selection
            return True
        except (ValueError,OSError,RuntimeError,TypeError) as exc:
            self.plugin.log('Live geography Globus unavailable',str(exc))
            self.stop_live_locations()
            return False

    def stop_live_locations(self):
        self.live_code=None
        self.live_selected=None
        if self.available():
            try:self.plugin.globus_remove(LIVE_LAYER)
            except (OSError,RuntimeError,ValueError):pass
            if self.game is None:
                try:self.plugin.globus_listen(False)
                except (OSError,RuntimeError,ValueError):pass

    def clicked(self, click):
        if self.live_code and "arcade:live" in self.bridge.tabs.opened and self.game is None:
            from .live_geography import marker_near
            lat,lon=_click_position(click)
            choice=marker_near(lat,lon,self.live_code)
            if choice and self.live_selected:
                self.live_selected(choice)
            return
        if not self.game or self.game.phase != "question" or TAB not in self.bridge.tabs.opened:
            return
        lat,lon=_click_position(click)
        try:
            self.game.answer(lat,lon)
            self._stop_timer()
            self._show_answer()
            self._refresh()
        except ValueError:
            return

    def _show_answer(self):
        answer=self.game.feedback
        if answer is None:return
        target={"lat":answer["target_lat"],"lon":answer["target_lon"]}
        marks=[{"id":"geo-target","kind":"point","at":target,"size":10,
                "colour":"#10d9a5","label":"Correct location",
                "tip":answer["answer"][:80]}]
        if answer["guess_lat"] is not None:
            guess={"lat":answer["guess_lat"],"lon":answer["guess_lon"]}
            marks += [{"id":"geo-guess","kind":"point","at":guess,"size":8,
                       "colour":"#fbbf24","label":"Your guess"},
                      {"id":"geo-distance","kind":"path","from":guess,"to":target,
                       "colour":"#fbbf24","width":2,"dash":True}]
        self.plugin.globus_layer(LAYER,"Globus Geography",marks,clicks=True)

    def _tick(self):
        self._stop_timer()
        if self.game and self.game.phase == "question" and TAB in self.bridge.tabs.opened:
            self.plugin.refresh(TAB)
            self._timer=self.plugin.after(1.0,self._tick)

    def _stop_timer(self):
        if self._timer is not None:
            try:self._timer.cancel()
            except (AttributeError,RuntimeError):pass
            self._timer=None

    def stop(self):
        self.stop_live_locations()
        self._stop_timer()
        if self.available():
            try:self.plugin.globus_listen(False)
            except (OSError,RuntimeError,ValueError):pass
            try:self.plugin.globus_remove(LAYER)
            except (OSError,RuntimeError,ValueError):pass
        self.game=None

    def paint(self, canvas):
        view=self.game.status() if self.game else {"phase":"menu"}
        w,h=canvas.width,canvas.height
        from .ragtime_tabs import _arcade_brand_mark, _arcade_eyebrow
        _arcade_brand_mark(canvas,26,20,28)
        canvas.font(25,bold=True)
        canvas.text_colour(ARCADE["text"])
        canvas.text(70,24,"GLOBUS GEOGRAPHY")
        _arcade_eyebrow(canvas,70,59,"SINGLE-PLAYER · LOCAL ONLY · 10 ROUND CHALLENGE",ARCADE["violet"])
        _arcade_panel(canvas,24,110,max(180,w-48),min(235,max(155,h-180)),accent=ARCADE["mint"])
        canvas.font(14,bold=True)
        canvas.text_colour(ARCADE["muted"])
        canvas.text(42,132,"NAME THE LOCATION" if view["phase"]=="question" else "GLOBUS MAP CHALLENGE")
        if view["phase"]=="question":
            canvas.font(30,bold=True)
            canvas.text_colour(ARCADE["text"])
            canvas.text(w/2,173,_arcade_fit(view["prompt"],w-92,30,bold=True),anchor="n")
            elapsed=max(0,int(self.game.clock()-self.game.started))
            canvas.font(16)
            canvas.text_colour(ARCADE["amber"])
            canvas.text(w/2,239,"Find it on the globe · %ds"%elapsed,anchor="n")
            canvas.font(13)
            canvas.text_colour(ARCADE["muted"])
            canvas.text(w/2,286,"One click is your answer. Rotate the globe freely.",anchor="n")
        elif view["phase"]=="feedback":
            result=view["feedback"]
            canvas.font(26,bold=True);canvas.text_colour(ARCADE["mint"])
            canvas.text(w/2,174,_arcade_fit(result["answer"],w-90,26,bold=True),anchor="n")
            canvas.font(23,bold=True);canvas.text_colour(ARCADE["amber"])
            canvas.text(w/2,220,"+%s POINTS"%result["points"],anchor="n")
            canvas.font(13);canvas.text_colour(ARCADE["text"])
            canvas.text(w/2,263,"Accuracy %s%%   ·   Speed %s%%"%(result["location"],result["speed"]),anchor="n")
        elif view["phase"]=="finished":
            canvas.font(38,bold=True);canvas.text_colour(ARCADE["amber"])
            canvas.text(w/2,182,"%s / 1,000"%view["total"],anchor="n")
            canvas.font(15);canvas.text_colour(ARCADE["mint"])
            canvas.text(w/2,258,"Your highest completed run is included in score gossip.",anchor="n")
        else:
            canvas.font(23,bold=True);canvas.text_colour(ARCADE["text"])
            canvas.text(w/2,188,"Choose a difficulty to begin",anchor="n")
            canvas.font(14);canvas.text_colour(ARCADE["muted"])
            canvas.text(w/2,242,"Country · Capital · Callsign Prefix · DXCC",anchor="n")

        if view.get("rounds"):
            done = len(self.game.responses)
            available = max(80.,w-72.)
            gap = 4.
            width = (available-(view["rounds"]-1)*gap)/view["rounds"]
            top = min(h-54,382)
            for i in range(view["rounds"]):
                canvas.pen(None)
                canvas.brush(ARCADE["mint"] if i<done else ARCADE["surface"])
                canvas.rect(36+i*(width+gap),top,width,8,radius=4)
            canvas.font(12)
            canvas.text_colour(ARCADE["muted"])
            canvas.text(36,top+19,"%s / %s answers · %s points"%(
                done,view["rounds"],sum(r["points"] for r in self.game.responses)))
