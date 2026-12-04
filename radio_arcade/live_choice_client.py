"""Polished local choice interface for optional extended Arcade Live codes."""
from __future__ import annotations
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QGridLayout,
    QPushButton,QHBoxLayout)


class LiveChoiceDialog(QDialog):
    def __init__(self,code,challenge,parent=None):
        super().__init__(parent)
        self.answer=None
        self.challenge=challenge
        self.setWindowTitle('Arcade Live · '+code)
        self.setMinimumSize(650,440)
        self.setStyleSheet('''QDialog{background:#091C2C;color:#EDF9FE}
            QLabel{color:#EDF9FE} QPushButton{color:#F3FBFF;background:#15384A;
            border:1px solid #31566D;border-radius:12px;padding:14px;font-weight:bold;
            font-size:15px} QPushButton:checked{border:2px solid #4DE6B5;background:#194B47}
            QPushButton:hover{border-color:#4DE6B5}''')
        root=QVBoxLayout(self);root.setSpacing(13)
        header=QLabel('RADIO ARCADE  /  '+code.upper())
        header.setStyleSheet('color:#47E6B5;font-size:16px;font-weight:800')
        root.addWidget(header)
        prompt=QLabel(challenge.get('prompt') or 'Choose A–D')
        prompt.setWordWrap(True)
        prompt.setStyleSheet('font-size:25px;font-weight:bold')
        root.addWidget(prompt)
        grid=QGridLayout();grid.setSpacing(11);root.addLayout(grid,stretch=1)
        self.buttons={}
        for i,choice in enumerate(challenge.get('choices',[])[:4]):
            letter='ABCD'[i]
            button=QPushButton(letter+'     '+str(choice))
            button.setCheckable(True)
            button.setMinimumHeight(76)
            button.clicked.connect(lambda _,letter=letter:self.select(letter))
            grid.addWidget(button,i//2,i%2)
            self.buttons[letter]=button
        controls=QHBoxLayout();root.addLayout(controls)
        self.status=QLabel('Select one choice. No RF transmission until you confirm.')
        self.status.setWordWrap(True)
        self.status.setStyleSheet('color:#A7BFD0;font-size:13px')
        controls.addWidget(self.status,stretch=1)
        cancel=QPushButton('Cancel');cancel.clicked.connect(self.reject);controls.addWidget(cancel)
        self.confirm=QPushButton('Transmit answer')
        self.confirm.setEnabled(False)
        self.confirm.clicked.connect(self.accept)
        controls.addWidget(self.confirm)

    def select(self,letter):
        if letter not in self.buttons:return
        self.answer=letter
        for code,button in self.buttons.items():button.setChecked(letter==code)
        self.status.setText(letter+' selected · review before transmitting')
        self.confirm.setEnabled(True)


def ask_live_choice(parent,code,challenge):
    dialog=LiveChoiceDialog(code,challenge,parent)
    if dialog.exec()==QDialog.DialogCode.Accepted:return dialog.answer
    return None
