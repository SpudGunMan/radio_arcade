"""Standalone Qt gear shifter using Ragtime's mode map and gear rules.

No Ragtime plugin UI, no data2g-host modifications. An explicitly selected
mode is sent to the existing BroadcastConnection, once the host ACKs it.
"""
from __future__ import annotations
from pathlib import Path
from PySide6.QtCore import Qt,Signal,QPointF
from PySide6.QtGui import QColor,QPainter,QPen,QBrush,QFont
from math import log10
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,
    QPushButton,QFileDialog,QMessageBox,QTableWidget,QTableWidgetItem,QHeaderView,
    QLineEdit,QWidget,QToolTip)
from .gearbox import PATHS,WIDTHS,gears,parse_modes,short_names,valid_mode


class SubmodeMap(QWidget):
    """Ragtime-style rate-versus-threshold scatterplot, no live S/N claims."""
    modePicked=Signal(str)
    COLORS={'FSK':'#14b8a6','QPSK':'#3b82f6','QAM16':'#9b6aff',
            'QAM64':'#f070a8','QAM256':'#ed8d54','Polar':'#e9bb55'}

    def __init__(self,parent=None):
        super().__init__(parent)
        self.modes={};self.path='awgn';self.width_cap=2400
        self.selected='';self.ladder=set();self.positions={}
        self.setMinimumHeight(205)
        self.setMouseTracking(True)
        self.setToolTip('Each dot is a Data2G mode; click to select it locally')

    def set_data(self,modes,path,width,ladder,selected):
        self.modes=modes;self.path=path;self.width_cap=width
        self.ladder=set(ladder);self.selected=selected
        self.update()

    def _point(self,mode):
        w=max(1,self.width()-65);h=max(1,self.height()-56)
        bps=max(20.0,min(10000.0,mode['bps']))
        th=max(-20.0,min(35.0,mode['th'][self.path]))
        x=43+w*log10(bps/20.0)/log10(10000.0/20.0)
        y=10+h*(35-th)/55
        return QPointF(x,y)

    def paintEvent(self,event):
        painter=QPainter(self);painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(),QColor('#0B2232'))
        painter.setFont(QFont('Sans Serif',9))
        w=self.width();h=self.height()
        self.positions={}
        for threshold in (-20,-10,0,10,20,30):
            y=10+max(1,h-56)*(35-threshold)/55
            painter.setPen(QColor('#24455C'))
            painter.drawLine(40,int(y),w-19,int(y))
            painter.setPen(QColor('#8DB6C8'))
            painter.drawText(2,int(y)+4,f'{threshold:+}dB')
        for rate in (20,100,500,2000,10000):
            x=43+max(1,w-65)*log10(rate/20.0)/log10(500)
            painter.setPen(QColor('#203B4F'))
            painter.drawLine(int(x),10,int(x),h-42)
            painter.setPen(QColor('#8DB6C8'))
            painter.drawText(int(x)-15,h-25,f'{rate:g}')
        painter.setPen(QColor('#BED7E3'))
        painter.drawText(w//2-48,h-5,'Payload bit/s →')
        for name,facts in self.modes.items():
            if self.path not in facts['th']:continue
            point=self._point(facts);self.positions[name]=point
            active=facts['hz']<=self.width_cap
            mod=facts['mod'].upper().replace('-','').replace(' ','')
            color=QColor(next((v for k,v in self.COLORS.items() if k.upper() in mod),'#8EA9B8'))
            if not active:color=QColor('#526273')
            painter.setPen(QPen(QColor('#FFE19D') if name==self.selected else
                                QColor('#A9D5E9') if name in self.ladder else color,
                                2.8 if name==self.selected else 1.4))
            painter.setBrush(QBrush(color) if active else QBrush(QColor('#0B2232')))
            radius=7 if name==self.selected else 5 if name in self.ladder else 3.5
            painter.drawEllipse(point,radius,radius)
        painter.end()

    def _near(self,pos):
        matches=sorted(((pos-point).manhattanLength(),name) for name,point in self.positions.items()
                       if self.modes[name]['hz']<=self.width_cap)
        return matches[0][1] if matches and matches[0][0]<16 else None

    def mouseMoveEvent(self,event):
        name=self._near(event.position())
        if name:
            m=self.modes[name]
            QToolTip.showText(event.globalPosition().toPoint(),
                f'{name} · {m["bps"]:.0f} bit/s · {m["hz"]} Hz · '
                f'{m["th"][self.path]:+.1f} dB',self)
        else:QToolTip.hideText()

    def mousePressEvent(self,event):
        name=self._near(event.position())
        if name:self.modePicked.emit(name)


class GearshiftDialog(QDialog):
    mode_selected=Signal(str)

    def __init__(self,current_mode='',modes=None,parent=None):
        super().__init__(parent)
        self.setWindowTitle('Radio Arcade · Gearshift')
        self.resize(730,680)
        self.setMinimumWidth(420)
        self.setStyleSheet('''QDialog{background:#081B2B;color:#EAF7FD}
            QLabel{color:#EAF7FD} QComboBox,QTableWidget{background:#112D40;
            color:#F1FCFF;border:1px solid #497085;border-radius:6px;padding:5px}
            QHeaderView::section{background:#163C50;color:#E8F9FF;padding:6px}
            QTableWidget::item:selected{background:#196857;color:#FFF}
            QPushButton{background:#18435A;color:#EFFAFF;border:1px solid #497085;
            border-radius:8px;padding:10px;font-weight:700}
            QPushButton:disabled{color:#698899}''')
        self.modes=modes or {}
        self.current_mode=current_mode or ''
        self._names=short_names(self.modes) if self.modes else {}
        outer=QVBoxLayout(self)
        title=QLabel('⚙  DATA2G GEARSHIFT')
        title.setStyleSheet('font-size:19px;font-weight:900;color:#49E7B7')
        outer.addWidget(title)
        self.status=QLabel('Current mode: '+(self.current_mode or 'Data2G default'))
        self.status.setWordWrap(True);outer.addWidget(self.status)
        self.source=QLabel("Mode source: local map"); self.source.setWordWrap(True); outer.addWidget(self.source)
        controls=QHBoxLayout();outer.addLayout(controls)
        self.width=QComboBox()
        for w in WIDTHS:self.width.addItem(f'{w} Hz',w)
        self.width.setCurrentIndex(self.width.findData(2400))
        controls.addWidget(self.width)
        self.path=QComboBox()
        for key,name in PATHS.items():self.path.addItem(name,key)
        controls.addWidget(self.path)
        self.load_file=QPushButton('Load thresholds…')
        self.load_file.clicked.connect(self.open_file)
        controls.addWidget(self.load_file)
        self.explanation=QLabel('Load a Data2G Submode Map JSON to see the gears. '
            'This uses Ragtime’s ladder rules. No S/N data means no automatic gear selection.')
        self.explanation.setWordWrap(True);outer.addWidget(self.explanation)
        self.map=SubmodeMap(self)
        self.map.modePicked.connect(self._select_map_mode)
        outer.addWidget(self.map)
        self.table=QTableWidget(0,5)
        self.table.setHorizontalHeaderLabels(['Gear','Mode','Rate','S/N needed','Width'])
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.itemSelectionChanged.connect(self._selection)
        outer.addWidget(self.table,1)
        manual_row=QHBoxLayout();outer.addLayout(manual_row)
        manual_row.addWidget(QLabel('Mode name:'))
        self.manual=QLineEdit(self.current_mode)
        self.manual.setPlaceholderText('e.g. n10-qpsk-r1/3')
        self.manual.setObjectName('gearshift-manual-mode')
        manual_row.addWidget(self.manual,1)
        bottom=QHBoxLayout();outer.addLayout(bottom)
        self.apply=QPushButton('Apply selected mode')
        self.apply.setObjectName('gearshift-apply')
        self.apply.clicked.connect(self._apply)
        bottom.addWidget(self.apply)
        done=QPushButton('Done');done.clicked.connect(self.accept);bottom.addWidget(done)
        self.manual.textChanged.connect(self._selection)
        self.width.currentIndexChanged.connect(self.refresh)
        self.path.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def open_file(self):
        filename,_=QFileDialog.getOpenFileName(self,'Open Data2G mode thresholds','','JSON (*.json)')
        if not filename:return
        try:self.load_modes(filename)
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,'Thresholds unavailable',str(exc))

    def load_modes(self,data):
        self.modes=parse_modes(data)
        self._names=short_names(self.modes)
        self.refresh()

    def refresh(self,*_):
        self.table.setRowCount(0)
        if not self.modes:
            self.map.setVisible(False)
            self.explanation.setText('No mode thresholds loaded. Choose “Load thresholds…” '
                'and select Data2G’s mode_thresholds.json / Submode Map. '
                'Your existing modem mode remains unchanged.')
            self._selection()
            return
        self.map.setVisible(True)
        path=self.path.currentData();width=self.width.currentData()
        choices=gears(self.modes,path,width)
        for i,name in enumerate(choices):
            facts=self.modes[name]
            values=[str(i+1),self._names.get(name,name)+' · '+name,
                    f'{facts["bps"]:.0f} bit/s',f'{facts["th"][path]:+.1f} dB',
                    str(facts['hz'])+' Hz']
            row=self.table.rowCount();self.table.insertRow(row)
            for col,value in enumerate(values):
                item=QTableWidgetItem(value);item.setData(Qt.ItemDataRole.UserRole,name)
                self.table.setItem(row,col,item)
            if name==self.current_mode:self.table.selectRow(row)
        self.map.set_data(self.modes,path,width,choices,self.current_mode)
        self.explanation.setText(f'{len(choices)} Ragtime-style gears · {len(self.modes)} known modes. '
            'Manual selection only; S/N-based Auto needs a live measurement feed.')
        self._selection()

    def _select_map_mode(self,name):
        self.manual.setText(name)
        self.map.selected=name;self.map.update()
        for i in range(self.table.rowCount()):
            if self.table.item(i,0).data(Qt.ItemDataRole.UserRole)==name:
                self.table.selectRow(i)
                break
        else:self.table.clearSelection()

    def _selection(self,*_):
        selected=self.table.selectedItems()
        if selected:
            chosen=selected[0].data(Qt.ItemDataRole.UserRole)
            if chosen and self.manual.text()!=chosen:
                self.manual.blockSignals(True)
                self.manual.setText(chosen)
                self.manual.blockSignals(False)
            self.map.selected=chosen
            self.map.update()
        try:
            valid_mode(self.manual.text())
            self.apply.setEnabled(True)
        except ValueError:
            self.apply.setEnabled(False)

    def _apply(self):
        mode=valid_mode(self.manual.text())
        self.mode_selected.emit(mode)
        # Keep the window open, as Ragtime's popup does. The parent reports
        # success/failure and updates the display after host acknowledgment.

    def set_current_mode(self,name):
        self.current_mode=name
        self.status.setText('Current mode: '+name)
        self.manual.setText(name)
        self.refresh()
