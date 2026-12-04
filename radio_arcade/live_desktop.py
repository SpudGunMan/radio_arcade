"""Standalone live game presentation sharing the engine with the native plugin."""
from html import escape
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QPushButton,QLabel,
    QTextBrowser,QInputDialog,QMessageBox)

def show_live_games(parent):
    e=parent.engine
    if not e:return
    existing=getattr(parent,"_live_dialog",None)
    if existing and existing.isVisible():
        existing.raise_();return
    d=QDialog(parent);parent._live_dialog=d
    d.setWindowTitle("Radio Arcade · Live Games");d.resize(850,680)
    root=QVBoxLayout(d)
    row=QHBoxLayout();root.addLayout(row)
    heading=QLabel("RADIO ARCADE LIVE · Amateur radio trivia")
    heading.setStyleSheet("font-size:20px;font-weight:bold;color:#00cfa7")
    root.addWidget(heading)
    view=QTextBrowser();root.addWidget(view)
    def action(fn):
        try:fn()
        except (ValueError,OSError,RuntimeError) as ex:QMessageBox.warning(d,"Live Games",str(ex))
        refresh()
    def start():
        minutes,ok=QInputDialog.getInt(d,"Host trivia","Minutes per question (span several SDRs)",60,1,1440)
        if ok:action(lambda:e.live_games.start(minutes))
    def submit():
        code,ok=QInputDialog.getText(d,"Live trivia","Round code from stream")
        if not ok:return
        answer,ok=QInputDialog.getItem(d,"Live trivia","Answer to transmit",list("ABCD"),0,False)
        if ok:action(lambda:e.submit_live_answer(code,answer))
    host=QPushButton("Host trivia");host.clicked.connect(start);row.addWidget(host)
    send=QPushButton("Submit answer");send.clicked.connect(submit);row.addWidget(send)
    reveal=QPushButton("Reveal");reveal.clicked.connect(lambda:action(e.live_games.reveal));row.addWidget(reveal)
    end=QPushButton("End game");end.clicked.connect(lambda:action(e.live_games.end));row.addWidget(end)
    def refresh():
        if parent.engine is not e:d.close();return
        data=e.live_games.snapshot();r=data["round"]
        host.setEnabled(not data["active"]);send.setEnabled(e.tx_enabled and not e.observer_mode and not data["active"])
        reveal.setEnabled(bool(data["active"] and r and not r["revealed"]));end.setEnabled(data["active"])
        out=["<p>Host receives only. Players transmit one answer. No RF acknowledgment.</p>"]
        if r:
            import time
            seconds=max(0,int(r["deadline"]-time.time()))
            out.append(f'<h2>Round {r["code"]} · '+("REVEALED" if r["revealed"] else f"{seconds//60:02d}:{seconds%60:02d} remaining")+'</h2>')
            out.append("<h2>"+escape(r["question"])+"</h2>")
            for i,c in enumerate(r["choices"]):
                correct=r["revealed"] and i==r["correct"]
                out.append(f'<p style="font-size:17px;color:{"#36c99a" if correct else "inherit"}">{chr(65+i)}. {escape(c)}{" ✓" if correct else ""}</p>')
            out.append(f'<h3>Submissions ({len(r["entries"])})</h3>')
            for x in r["entries"]:
                out.append("<p>"+escape(x["callsign"])+(" — ✓ +100" if x.get("correct") else " — incorrect" if r["revealed"] else " — received")+"</p>")
        for key,label in (("game","Current game"),("all_time","All-time leaderboard")):
            out.append("<h3>"+label+"</h3>")
            for x in data[key]:out.append(f'<p>{escape(x["callsign"])} — {x["points"]}</p>')
        html="".join(out)
        if getattr(d,"_last_html",None)!=html:
            scroll=view.verticalScrollBar().value();view.setHtml(html);view.verticalScrollBar().setValue(scroll);d._last_html=html
    timer=QTimer(d);timer.timeout.connect(refresh);timer.start(1000)
    d.finished.connect(lambda _:timer.stop());refresh();d.show()
