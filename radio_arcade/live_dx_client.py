"""Opt-in Qt client dialog. Entering/selecting a grid never transmits RF."""
from __future__ import annotations

from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QLineEdit,QCheckBox,QDialogButtonBox,QMessageBox
from .live_dx import normalize_grid
from .live_dx_profile import remembered_grid


class DXCheckinDialog(QDialog):
    def __init__(self,code,engine,parent=None):
        super().__init__(parent)
        self.grid=None
        self.remember=False
        self.setWindowTitle('DX Challenge · '+code)
        self.setMinimumWidth(520)
        self.setStyleSheet('''QDialog{background:#0A1C2C;color:#E8FAFC}
            QLabel,QCheckBox{color:#E8FAFC;font-size:14px}
            QLineEdit{background:#19364A;color:#FFFFFF;border:1px solid #4B8797;
                border-radius:8px;padding:11px;font-size:20px;font-weight:bold}
            QPushButton{background:#174B54;color:#F1FBFD;border:1px solid #397987;
                border-radius:8px;padding:10px;font-weight:bold}''')
        root=QVBoxLayout(self);root.setSpacing(14)
        title=QLabel('LONGEST CHECK-IN  ·  '+code)
        title.setStyleSheet('color:#46E7B6;font-weight:bold;font-size:20px')
        root.addWidget(title)
        explanation=QLabel('Share an approximate 4-character Maidenhead grid. '
            'The receiving SDR provides its own trusted position; distance is calculated from your reported grid.')
        explanation.setWordWrap(True);root.addWidget(explanation)
        self.field=QLineEdit()
        self.field.setPlaceholderText('CN85')
        self.field.setMaxLength(4)
        self.field.setText(remembered_grid(engine))
        root.addWidget(self.field)
        self.checkbox=QCheckBox('Remember this grid on this device for future check-ins')
        self.checkbox.setChecked(False);root.addWidget(self.checkbox)
        safety=QLabel('Your grid is included in the RF packet (2 bytes). '
            'Nothing is sent until you press Transmit Check-In. Grid locations are self-reported, not independently verified.')
        safety.setStyleSheet('color:#9EB9CE');safety.setWordWrap(True)
        root.addWidget(safety)
        controls=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        controls.button(QDialogButtonBox.StandardButton.Ok).setText('Transmit Check-In')
        controls.accepted.connect(self.accept)
        controls.rejected.connect(self.reject)
        root.addWidget(controls)

    def accept(self):
        try:self.grid=normalize_grid(self.field.text())
        except ValueError as exc:
            QMessageBox.warning(self,'Invalid grid',str(exc));return
        self.remember=self.checkbox.isChecked()
        super().accept()


def ask_dx_checkin(parent,code,engine):
    dialog=DXCheckinDialog(code,engine,parent)
    if dialog.exec()!=QDialog.DialogCode.Accepted:return None
    return dialog.grid,dialog.remember
