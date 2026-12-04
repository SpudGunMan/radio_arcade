"""Standalone live game presentation sharing the engine with the native plugin."""
from html import escape
from PySide6.QtCore import QTimer,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QPushButton,QLabel,
    QTextBrowser,QInputDialog,QMessageBox)

def show_live_games(parent):
    e=parent.engine
    if not e:return
    existing=getattr(parent,"_live_dialog",None)
    if existing and existing.isVisible():
        existing.raise_();return
    d=QDialog(parent);parent._live_dialog=d
    # Qt's system palette may be light even in the dark Ragtime desktop.
    # Style the complete control window, not only the countdown and labels.
    d.setStyleSheet("""
        QDialog { background-color:#081B2B; color:#EAF7FD; }
        QLabel { color:#EAF7FD; }
        QTextBrowser { background:#10273A; color:#EAF7FD;
            border:1px solid #385A70; border-radius:12px; padding:11px; }
        QPushButton { background:#184156; color:#F1FBFF;
            border:1px solid #47748A; border-radius:9px;
            padding:9px 12px; font-weight:bold; }
        QPushButton:hover { border-color:#46E7B6; background:#22546A; }
        QPushButton:disabled { color:#7795A6; background:#152939; border-color:#2C4251; }
        QScrollBar:vertical { background:#10273A; width:12px; }
        QScrollBar::handle:vertical { background:#3B6778; border-radius:5px; }
        QProgressBar { background:#0D2736; border:1px solid #385A70; border-radius:6px; }
    """)
    from .live_feed_hosts import ShowHosts,selected_stream_url
    follower=ShowHosts(e)
    d.setWindowTitle("Radio Arcade · Live Games");d.resize(850,680)
    root=QVBoxLayout(d)
    row=QHBoxLayout();root.addLayout(row)
    heading=QLabel("RADIO ARCADE LIVE")
    heading.setStyleSheet("font-size:20px;font-weight:bold;color:#00cfa7")
    root.addWidget(heading)
    # The spectator PIN is public by design; never display header credentials.
    from .live_broadcast import configured_netbird_pin
    pin=configured_netbird_pin()
    if pin:
        pin_label=QLabel('WEB VIEWER PIN  '+pin+'   ·   arcade-live.ag7su.com')
        pin_label.setStyleSheet('color:#FFCF78;background:#3D3022;'
            'border:1px solid #927144;border-radius:9px;padding:11px;'
            'font-size:19px;font-weight:900')
        root.addWidget(pin_label)
    from .live_presentation import countdown, VoteMotion, AchievementFeed
    motion=VoteMotion()
    feed=AchievementFeed()
    clock_label=QLabel();clock_label.setStyleSheet("font-size:38px;font-weight:900;color:#ffcb66")
    root.addWidget(clock_label)
    notice_label=QLabel();notice_label.setStyleSheet("font-size:20px;font-weight:bold;color:#36c99a;background:#145345;padding:10px")
    notice_label.hide();root.addWidget(notice_label)
    from PySide6.QtWidgets import QProgressBar
    votes=[]
    for i in range(4):
        label=QLabel();label.setStyleSheet("font-size:16px;font-weight:bold")
        bar=QProgressBar();bar.setRange(0,1000);bar.setTextVisible(False);bar.setFixedHeight(14)
        root.addWidget(label);root.addWidget(bar);votes.append((label,bar))
        label.hide();bar.hide()
    view=QTextBrowser();root.addWidget(view)
    def action(fn):
        try:fn()
        except (ValueError,OSError,RuntimeError) as ex:QMessageBox.warning(d,"Live Games",str(ex))
        refresh()
    def start():
        from .live_host_ui import LiveHostSetupDialog
        setup=LiveHostSetupDialog(d)
        if setup.exec()==QDialog.DialogCode.Accepted:
            values=setup.config()
            action(lambda:e.live_games.start(**values))
    def advance():
        from .live_games import GAMES
        game,ok=QInputDialog.getItem(d,"Next round","Game",list(GAMES),0,False)
        if not ok:return
        bands=e.live_games.snapshot()["bands"]
        band=None
        if bands:
            band,ok=QInputDialog.getItem(d,"Next round","Band",bands,0,False)
            if not ok:return
        action(lambda:e.live_games.next_round(game,band))
    def submit(code_override=None):
        from .live_games import submission
        from .live_round_codes import code_hint,split_code
        from .live_extended import reconstruct
        if code_override:
            code,ok=code_override,True
        else:
            code,ok=QInputDialog.getText(d,"Identify live game","4 hex digits, or optional 8-digit extended code")
        if not ok:return
        code=code.strip().upper()
        try:
            short,descriptor=split_code(code)
            challenge=reconstruct(code) if descriptor is not None else None
            submission(e.callsign,code,"A")
        except ValueError as exc:
            QMessageBox.warning(d,"Invalid game code",str(exc))
            return
        hint=code_hint(code)
        title=hint["title"] if hint else "Legacy / unrecognized game"
        activity=hint["activity"] if hint else "answer"
        if hint and hint['game_key']=='dx_checkin':
            from .live_dx_client import ask_dx_checkin
            from .live_dx_profile import save_grid
            result=ask_dx_checkin(d,code,e)
            if result:
                grid,remember=result
                def checkin():
                    if remember:save_grid(e,grid)
                    e.submit_live_checkin(code,grid)
                action(checkin)
            return
        if hint and hint["game_key"]=="geography":
            from .live_geo_client import show_live_geo_choices
            answer=(show_live_geo_choices(d,short,challenge['prompt']) if challenge else
                    show_live_geo_choices(d,short))
            if answer:action(lambda:e.submit_live_answer(code,answer))
            return
        if challenge and challenge.get('choices'):
            from .live_choice_client import ask_live_choice
            answer=ask_live_choice(d,code,challenge)
            if answer:action(lambda:e.submit_live_answer(code,answer))
            return
        answer,ok=QInputDialog.getItem(d,title+" · "+code,
            "Select " + ("your vote" if activity=="vote" else "your answer") + " from the announced choices",list("ABCD"),0,False)
        if ok:action(lambda:e.submit_live_answer(code,answer))
    host=QPushButton("Host event");host.clicked.connect(start);row.addWidget(host)
    send=QPushButton("Submit answer / vote");send.clicked.connect(lambda:submit());row.addWidget(send)
    join=QPushButton('Join current show');join.clicked.connect(lambda:submit(
        (follower.current().get('extended_code') or follower.current().get('round_code'))
        if follower and follower.current() and follower.current().get('active') else None))
    row.addWidget(join)
    def open_sources():
        from .live_feed_settings_ui import configure_show_hosts
        configure_show_hosts(d,follower)
        refresh()
    sources=QPushButton('Show sources…')
    sources.clicked.connect(open_sources)
    source_row=QHBoxLayout();source_row.addWidget(sources)
    watch=QPushButton('▶ Watch Live')
    def open_stream():
        url=selected_stream_url(follower)
        if url and not QDesktopServices.openUrl(QUrl(url)):
            QMessageBox.information(d,'Watch Live','Open this stream in your browser:\n'+url)
    watch.clicked.connect(open_stream)
    source_row.addWidget(watch)
    root.insertLayout(3,source_row)
    reveal=QPushButton("Reveal");reveal.clicked.connect(lambda:action(e.live_games.reveal));row.addWidget(reveal)
    next_round=QPushButton("Next round");next_round.clicked.connect(advance);row.addWidget(next_round)
    end=QPushButton("End event");end.clicked.connect(lambda:action(e.live_games.end));row.addWidget(end)
    from .live_broadcast import show_broadcast
    screen=QPushButton("Broadcast View  ⛶")
    screen.setToolTip("Open 16:9 presentation; press F11 for fullscreen, Esc to close")
    screen.clicked.connect(lambda:show_broadcast(parent))
    root.insertWidget(2,screen)
    def refresh():
        if parent.engine is not e:d.close();return
        data=e.live_games.snapshot();r=data["round"]
        label,value=countdown(data);clock_label.setText(label+"  "+value)
        timing=data.get('timing') or {}
        from .live_presets import PRESETS
        pace=timing.get('preset')
        d.setWindowTitle('Radio Arcade · Live Games'+
            (' · '+PRESETS[pace].label if pace in PRESETS else ''))
        motion.update(data)
        notice=feed.update(data)
        notice_label.setVisible(bool(notice))
        if notice:
            notice_label.setText(notice["callsign"]+" · "+notice["title"].upper()+" — "+notice["detail"])
            notice_label.setStyleSheet(f"font-size:20px;font-weight:bold;color:#36c99a;background:#145345;padding:8px;border:{1+round(3*feed.emphasis())}px solid #36c99a;border-radius:6px")
        ballot=data.get("ballot");bars=motion.values()
        for i,(label_widget,bar) in enumerate(votes):
            visible=bool(ballot and i<len(ballot["counts"]))
            label_widget.setVisible(visible);bar.setVisible(visible)
            if visible:
                lead=i in ballot["leaders"] and not r["revealed"]
                winner=r["revealed"] and i in r.get("winners",[])
                label_widget.setText(chr(65+i)+". "+r["choices"][i]+f"   {ballot['counts'][i]} votes"+("  · LEADING" if lead else "")+("  · NEW VOTE" if motion.pulse(i) else ""))
                label_widget.setStyleSheet("font-size:16px;font-weight:bold;color:"+("#36c99a" if lead or winner else "#ffcb66" if motion.pulse(i) else "palette(text)"))
                bar.setStyleSheet("QProgressBar{background:#172a38;border:1px solid #456074;border-radius:5px;}QProgressBar::chunk{background:"+("#36c99a" if lead or winner else "#ffcb66")+";border-radius:4px;}")
                bar.setValue(round(bars[i]*1000))
        host.setEnabled(not data["active"]);send.setEnabled(e.tx_enabled and not e.observer_mode and not data["active"])
        remote=follower.current() if follower else None
        stream_url=selected_stream_url(follower)
        watch.setEnabled(bool(stream_url))
        watch.setToolTip(stream_url or "Selected host has not advertised a stream link")
        join.setVisible(follower.connected)
        join.setEnabled(bool(remote and remote.get('active') and send.isEnabled()))
        reveal.setEnabled(bool(data["active"] and r and not r["revealed"]));end.setEnabled(data["active"]);next_round.setEnabled(bool(data["active"] and data["mode"]=="manual" and r and r["revealed"]))
        out=["<p>Host receives only. Players transmit one answer or vote. No RF acknowledgment.</p>", "<h3>"+escape(data["mode"] or "Ready")+" · "+escape(data["band"] or "Any band")+"</h3>"]
        if remote and remote.get('active'):
            out.append('<h3 style="color:#46E7B6">LIVE SHOW · '+escape(str(remote.get('title') or 'Arcade Live'))+'</h3>')
            out.append('<p>GAME CODE '+escape(str(remote.get('round_code') or ''))+
                (' · EXTENDED '+escape(str(remote['extended_code'])) if remote.get('extended_code') else '')+'</p>')
            out.append('<p>'+escape(str(remote.get('prompt') or ''))+'</p>')
            for i,choice in enumerate(remote.get('options') or []):
                out.append('<p>'+chr(65+i)+'. '+escape(str(choice))+'</p>')
            if remote.get('receiver'):
                out.append('<p>SDR: '+escape(str(remote['receiver'].get('name') or ''))+'</p>')
            out.append('<p>Use Join current show to prepare a radio response; no automatic TX.</p>')
        elif follower.connected:
            out.append('<p>Public live feed: '+('waiting for show' if remote else 'connecting / offline')+'</p>')
        out.append('<p>FOLLOWING: '+escape(follower.label)+
                   (' · No data yet' if follower.connected and not remote else '')+'</p>')
        if timing:
            label=PRESETS[pace].label if pace in PRESETS else 'Custom'
            out.append('<p>PACE: '+escape(label)+f" · {timing['round_minutes']}m answers · "
                       f"{timing['vote_minutes']}m votes · {timing['reveal_seconds']}s reveal</p>")
        if r:
            import time
            seconds=max(0,int(r["deadline"]-time.time()))
            out.append(f'<h2>Round {r["code"]} · '+("REVEALED" if r["revealed"] else f"{seconds//60:02d}:{seconds%60:02d} remaining")+'</h2>')
            out.append("<h2>"+escape(r["question"])+"</h2>")
            for i,c in enumerate(r["choices"] if not ballot else []):
                correct=r["revealed"] and i in r.get("winners",[])
                if r["revealed"]:c += " · "+str(r["counts"][i])+(" votes" if r["voting"] else " answers")
                out.append(f'<p style="font-size:17px;color:{"#36c99a" if correct else "inherit"}">{chr(65+i)}. {escape(c)}{" ✓" if correct else ""}</p>')
            out.append(f'<h3>Submissions ({len(r["entries"])})</h3>')
            for x in r["entries"]:
                out.append("<p>"+escape(x["callsign"])+(" — voted" if r["revealed"] and r["voting"] else " — ✓ +100" if x.get("correct") else " — incorrect" if r["revealed"] else " — received")+"</p>")
        for key,label in (("game","Event leaderboard"),("all_time","All-time leaderboard")):
            out.append("<h3>"+label+"</h3>")
            for x in data[key]:out.append(f'<p>{escape(x["callsign"])} — {x["points"]}</p>')
        html="".join(out)
        if getattr(d,"_last_html",None)!=html:
            scroll=view.verticalScrollBar().value();view.setHtml(html);view.verticalScrollBar().setValue(scroll);d._last_html=html
        timer.setInterval(100 if motion.animating() or notice else 1000)
    timer=QTimer(d);timer.timeout.connect(refresh);timer.start(1000)
    d.finished.connect(lambda _:timer.stop())
    if follower:d.finished.connect(lambda _:follower.close())
    refresh();d.show()
