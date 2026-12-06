"""Standalone Qt settings for reusable Arcade Live show feed sources."""
from __future__ import annotations
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,
    QLineEdit,QFormLayout,QComboBox,QPushButton,QMessageBox,QWidget)


class ShowHostSettingsDialog(QDialog):
    """Save, select, edit, remove feeds; never transmit RF or reveal saved keys."""
    def __init__(self,hosts,parent=None):
        super().__init__(parent)
        self.hosts=hosts
        self.edit_original=None
        self.setWindowTitle('Arcade Live · Show Sources')
        self.setMinimumWidth(580)
        self.setStyleSheet('''QDialog{background:#141424;color:#E9F7FD}
        QLabel{color:#E9F7FD} QLineEdit,QComboBox{color:#E9F7FD;background:#0d0d18;
        border:1px solid #547283;border-radius:7px;padding:7px}
        QPushButton{background:#1d1d32;color:#EAFBFE;border:1px solid #65448d;
        padding:9px;border-radius:8px}''')
        root=QVBoxLayout(self);root.setSpacing(12)
        title=QLabel('CHOOSE YOUR ARCADE LIVE SHOW')
        title.setStyleSheet('font-size:19px;font-weight:bold;color:#45E8B8')
        root.addWidget(title)
        description=QLabel('The selected web feed supplies show information only. '
            'You can still enter a code from any host manually and transmit over radio.')
        description.setWordWrap(True);root.addWidget(description)
        row=QHBoxLayout();root.addLayout(row)
        self.sources=QComboBox();row.addWidget(self.sources,1)
        self.use=QPushButton('Use selected source');row.addWidget(self.use)
        self.use.clicked.connect(self.choose)
        self.sources.currentIndexChanged.connect(self.pick)
        self.state=QLabel();self.state.setWordWrap(True);root.addWidget(self.state)
        controls=QHBoxLayout();root.addLayout(controls)
        self.new=QPushButton('New source');self.new.clicked.connect(self.new_profile);controls.addWidget(self.new)
        self.remove=QPushButton('Remove source');self.remove.clicked.connect(self.remove_profile);controls.addWidget(self.remove)
        form=QWidget();layout=QFormLayout(form);root.addWidget(form)
        self.name=QLineEdit();self.name.setPlaceholderText('e.g. My Radio Club')
        self.url=QLineEdit();self.url.setPlaceholderText('https://arcade-live.example.com')
        self.header=QLineEdit();self.header.setPlaceholderText('Optional: X-Arcade-Feed-Key')
        self.secret=QLineEdit();self.secret.setEchoMode(QLineEdit.EchoMode.Password)
        self.secret.setPlaceholderText('Optional · leave blank to keep the existing secret')
        layout.addRow('Host name',self.name)
        layout.addRow('Show feed URL',self.url)
        layout.addRow('Auth header name',self.header)
        layout.addRow('Auth value',self.secret)
        helptext=QLabel('For NetBird Header Auth, enter the exact header name and secret. '
            'A saved secret is never displayed again. Authenticated feeds must use HTTPS '
            '(unless connecting to localhost). These values stay in a private local settings file.')
        helptext.setWordWrap(True);root.addWidget(helptext)
        actions=QHBoxLayout();root.addLayout(actions)
        self.save=QPushButton('Save and follow this host');self.save.clicked.connect(self.save_profile)
        actions.addWidget(self.save)
        close=QPushButton('Close');close.clicked.connect(self.accept);actions.addWidget(close)
        self.reload_sources()

    def reload_sources(self,selected=None):
        self.sources.blockSignals(True)
        self.sources.clear()
        for key,label in self.hosts.choices():self.sources.addItem(label,key)
        chosen=self.hosts.selected if selected is None else selected
        idx=self.sources.findData(chosen)
        self.sources.setCurrentIndex(max(0,idx))
        self.sources.blockSignals(False)
        self.pick()

    def pick(self,*_):
        name=self.sources.currentData()
        selected=self.hosts.profiles.get(name)
        self.edit_original=name if selected else None
        self.name.setText(selected['name'] if selected else '')
        self.url.setText(selected['url'] if selected else '')
        self.header.setText(selected['header_name'] if selected else '')
        self.secret.clear()  # NEVER redisplay a stored password.
        self.remove.setEnabled(bool(selected))
        self.state.setText('Current: '+self.hosts.label+
            (' · saved header credential' if selected and selected['header_value'] else ''))

    def new_profile(self):
        self.edit_original=None
        self.name.clear();self.url.clear();self.header.clear();self.secret.clear()
        self.name.setFocus()

    def choose(self):
        name=self.sources.currentData()
        try:self.hosts.set_selected(name if name is not None else '')
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,'Show sources',str(exc));return
        self.reload_sources()
        self.accept()

    def save_profile(self):
        try:
            self.hosts.save_profile(self.name.text(),self.url.text(),
                self.header.text(),self.secret.text(),original=self.edit_original,
                keep_secret=not bool(self.secret.text()))
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,'Show sources',str(exc));return
        self.reload_sources()
        self.accept()

    def remove_profile(self):
        if self.edit_original is None:return
        yes=QMessageBox.question(self,'Remove show host',
            'Remove '+self.edit_original+' and its locally saved credential?',
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No)
        if yes!=QMessageBox.StandardButton.Yes:return
        try:self.hosts.remove_profile(self.edit_original)
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,'Show sources',str(exc));return
        self.reload_sources()


def configure_show_hosts(parent,hosts):
    dialog=ShowHostSettingsDialog(hosts,parent)
    return dialog.exec()
