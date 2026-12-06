"""Integrated Arcade Live player: select code and answer without modal dialogs.

Entering/changing/choosing is entirely local. Only pressing the explicitly
labelled Transmit button invokes an RF operation from the hosting window.
"""
from __future__ import annotations
from PySide6.QtCore import Signal,Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLineEdit,QLabel,
    QPushButton,QGridLayout,QFrame,QCheckBox)
from .live_round_codes import split_code,code_hint
from .live_extended import reconstruct
from .live_geo_client import GeoMapWidget
from .live_dx_profile import remembered_grid,save_grid
from .live_dx import normalize_grid

class LivePlayerPanel(QFrame):
    transmit=Signal(str,str,bool)  # code, A-D OR 4-char grid, remember location

    def __init__(self,engine,parent=None):
        super().__init__(parent)
        self.engine=engine
        self.code=None
        self.choice=None
        self.game=None
        self.challenge=None
        self.feed_blocked=False
        self.distance_capable=False
        self.setObjectName('arcade-live-player')
        self.setStyleSheet('''QFrame#arcade-live-player{background:#112C3F;
            border:1px solid #42637B;border-radius:15px;} QLabel{color:#EAF7FD}
            QLineEdit{background:#071D2D;color:#F4FFFF;border:1px solid #497085;
            border-radius:9px;padding:10px;font-size:20px;font-weight:bold}
            QPushButton{background:#183D53;color:#EAF9FD;border:1px solid #426A7E;
            border-radius:10px;padding:12px;font-size:16px;font-weight:750}
            QPushButton:checked{background:#185C50;border:2px solid #46E7B6}
            QPushButton:disabled{color:#748D9D;background:#132638}
            QPushButton#send-answer{background:#14664F;color:#EDFFF9;border:2px solid #46E7B6;
            font-size:17px;font-weight:900}''')
        root=QVBoxLayout(self);root.setSpacing(9)
        title=QLabel('🎮  YOUR GAME CONTROLLER')
        title.setStyleSheet('font-size:16px;font-weight:900;color:#46E7B6')
        root.addWidget(title)
        line=QHBoxLayout();root.addLayout(line)
        self.input=QLineEdit();self.input.setObjectName('arcade-live-code')
        self.input.setPlaceholderText('Game code from the show')
        self.input.setMaxLength(9)
        self.input.returnPressed.connect(self.load)
        line.addWidget(self.input,1)
        self.load_button=QPushButton('Load game');self.load_button.clicked.connect(self.load)
        line.addWidget(self.load_button)
        self.heading=QLabel('Enter a game code, or join the selected show')
        self.heading.setStyleSheet('font-size:19px;font-weight:800')
        self.heading.setWordWrap(True)
        root.addWidget(self.heading)
        self.prompt=QLabel('Choose a show or load the announced game code.')
        self.prompt.setWordWrap(True)
        self.prompt.setStyleSheet('font-size:15px;color:#BBD7E5')
        root.addWidget(self.prompt)
        self.map_container=QWidget();geo_layout=QVBoxLayout(self.map_container)
        geo_layout.setContentsMargins(0,0,0,0)
        self.map=None
        root.addWidget(self.map_container)
        self.buttons=[]
        grid=QGridLayout();grid.setSpacing(9);root.addLayout(grid)
        for i,letter in enumerate('ABCD'):
            button=QPushButton(letter)
            button.setObjectName('arcade-answer-'+letter)
            button.setCheckable(True)
            button.clicked.connect(lambda _checked,l=letter:self.select(l))
            button.setMinimumHeight(57)
            grid.addWidget(button,i//2,i%2)
            self.buttons.append(button)
        self.grid_line=QWidget();grid_row=QHBoxLayout(self.grid_line)
        grid_row.setContentsMargins(0,0,0,0)
        self.grid_entry=QLineEdit();self.grid_entry.setMaxLength(4)
        self.grid_entry.setPlaceholderText('e.g. CN85')
        self.grid_entry.textChanged.connect(self._ready)
        grid_row.addWidget(QLabel('Your 4-char grid:'))
        grid_row.addWidget(self.grid_entry)
        self.remember=QCheckBox('Remember grid locally')
        grid_row.addWidget(self.remember)
        root.addWidget(self.grid_line)
        self.share_distance=QCheckBox("Share my 4-character grid for distance bonus")
        self.share_distance.setVisible(False)
        root.addWidget(self.share_distance)
        controls=QHBoxLayout();root.addLayout(controls)
        self.status=QLabel('Ready to choose · no RF sent')
        self.status.setWordWrap(True)
        self.status.setStyleSheet('color:#A8CDDF;font-size:13px')
        controls.addWidget(self.status,1)
        self.send=QPushButton('Transmit answer')
        self.send.setObjectName('send-answer')
        self.send.clicked.connect(self._send)
        controls.addWidget(self.send)
        self._show_inputs(False)

    def _show_inputs(self,dx):
        self.grid_line.setVisible(dx)
        self.share_distance.setVisible(bool(self.code and not dx and self.distance_capable and self.game not in ("game_vote","band_vote")))
        for i,button in enumerate(self.buttons):button.setVisible(bool(self.code) and not dx and (self.game!='qrp' or i==0))
        if self.map:self.map.setVisible(not dx and self.game=='geography')
        self._ready()

    def load(self,code=None):
        if isinstance(code,bool) or code is None:code=self.input.text()
        code=str(code).strip().upper()
        try:
            short,descriptor=split_code(code)
            challenge=reconstruct(code) if descriptor is not None else None
            hint=code_hint(code)
        except ValueError as exc:
            self.code=None;self.choice=None;self.game=None;self.challenge=None
            self.heading.setText('Invalid game code')
            self.prompt.setText(str(exc))
            self.status.setText('Check the code and try again · no RF sent')
            self._ready();return False
        self.distance_capable=False
        self.code=code;self.challenge=challenge;self.game=hint['game_key'];self.choice=None
        self.input.setText(code)
        self.heading.setText(hint['title']+'  ·  '+short)
        if self.game=='qrp':
            challenge=challenge or {'prompt':'Lowest successfully decoded SNR wins.','choices':['Check in']}
            self.challenge=challenge
        if self.game=='barricade':
            from .live_progression import team_for,ACTIONS
            team=team_for(getattr(self.engine,'callsign',''))
            self.heading.setText(hint['title']+' · '+str(team or 'No team')+' · '+short)
            challenge=challenge or {'prompt':'Choose one move for your team.','choices':list(ACTIONS)}
            self.challenge=challenge
        if challenge:
            self.prompt.setText(challenge.get('prompt') or 'Select your answer')
        else:
            self.prompt.setText('Choose A–D using the stream or net controller announcement. '
                                'The short code does not include the question text.')
        if self.map:
            self.map.setParent(None);self.map.deleteLater();self.map=None
        if self.game=='geography':
            self.map=GeoMapWidget(short,self.select)
            self.map.setMinimumSize(360,180)
            self.map.setMaximumHeight(210)
            self.map_container.layout().addWidget(self.map)
        choices=challenge.get('choices',[]) if challenge else []
        for i,button in enumerate(self.buttons):
            label='ABCD'[i]
            button.setText(label+' · '+str(choices[i]) if i<len(choices) else label)
            button.setChecked(False)
        if self.game=='dx_checkin':
            self.grid_entry.setText(remembered_grid(self.engine))
            self.send.setText('Transmit DX check-in')
        else:self.send.setText('Transmit '+('vote' if hint['activity']=='vote' else 'answer'))
        self.status.setText('Check your locator, then transmit' if self.game=='dx_checkin' else 'Choose an answer, then transmit')
        self._show_inputs(self.game=='dx_checkin')
        return True

    def apply_cue(self,cue):
        if not cue:return
        self.distance_capable=bool(cue.get("distance_scoring") and self.game not in ("dx_checkin","game_vote","band_vote") and remembered_grid(self.engine))
        self.share_distance.setVisible(self.distance_capable)
        if cue.get('prompt'):self.prompt.setText(str(cue['prompt']))
        options=cue.get('options') or []
        if options and self.game!='dx_checkin':
            for i,button in enumerate(self.buttons):
                button.setVisible(i<len(options))
                if i<len(options):button.setText('ABCD'[i]+' · '+str(options[i]))
            if self.choice and self.choice not in 'ABCD'[:len(options)]:self.choice=None
        self._ready()

    def select(self,letter):
        if letter not in 'ABCD' or not self.code or self.game=='dx_checkin':return
        self.choice=letter
        for i,button in enumerate(self.buttons):button.setChecked('ABCD'[i]==letter)
        if self.map:
            self.map.selected=letter;self.map.update()
        self.status.setText('Answer '+letter+' selected · click Transmit when ready')
        self._ready()

    def _ready(self,*_):
        ok=bool(self.code and (self.choice in 'ABCD' if self.choice else False))
        if self.game=='dx_checkin':
            try:normalize_grid(self.grid_entry.text());ok=bool(self.code)
            except ValueError:ok=False
        self.send.setEnabled(ok and not self.feed_blocked and self.engine.tx_enabled and not self.engine.observer_mode)

    def _send(self):
        if not self.send.isEnabled() or not self.code:return
        choice=self.choice
        if self.game=='dx_checkin':
            try:choice=normalize_grid(self.grid_entry.text())
            except ValueError:return
        if not choice:return
        self.transmit.emit(self.code,choice,bool(self.game=='dx_checkin' and self.remember.isChecked()))

    def sent(self,ok=True):
        if ok:self.status.setText('RF submission requested · no reception confirmation available')
