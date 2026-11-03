"""Read-only comparison of raw-frame landmarks and their map disagreement."""

import json
from pathlib import Path

from PySide6.QtCore import QPointF,Qt
from PySide6.QtGui import QColor,QPen
from PySide6.QtWidgets import (QAbstractItemView,QApplication,QComboBox,QHeaderView,QHBoxLayout,
    QLabel,QPushButton,QSplitter,QTableWidget,QTableWidgetItem,QTabWidget,QTextEdit,QVBoxLayout,QWidget)

from stitching_viewer import ImageView


class MapQualityViewer(QWidget):
    def __init__(self,map_directory,quality_directory):
        super().__init__()
        self.map_directory=Path(map_directory)
        self.directory=Path(quality_directory)
        self.report=json.loads((self.directory/"quality.json").read_text())
        self.landmarks=self.report["landmarks"]
        self.setWindowTitle("Kartenqualitaet · Boden und erhoehte Bildstellen")
        self.resize(1420,900)
        self.setMinimumSize(1050,700)
        self.setStyleSheet("QWidget {font-family: Arial; font-size: 13px; color: #18334b; background: #f2f5f9;} QComboBox,QPushButton {background: white; padding: 6px; border: 1px solid #b9cbdc;} QTableWidget,QTextEdit {background: white;}")
        root=QVBoxLayout(self)
        root.setContentsMargins(18,18,18,14)
        title=QLabel("Kartenqualitaet an separaten Bildreferenzen")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")
        root.addWidget(title)
        root.addWidget(QLabel("BILDPRUEFUNG IN PIXELN · visuelle Markierungen · keine vermessene Boden- oder GPS-Genauigkeit"))
        for surface,label in [("ground","Bodenmarkierungen"),("elevated","Erhoehte Lampen")]:
            group=self.report["groups"][surface]
            if group["pair_comparisons"]:
                root.addWidget(QLabel(f"{label}: {group['landmarks']} Bildstellen · Median {group['median_gap_px']:.2f} px · "
                    f"Maximum {group['max_gap_px']:.2f} px · {group['pairs_above_declared_tolerance']}/{group['pair_comparisons']} Paare ueber Markierungsbudget"))
        split=QSplitter()
        self.tabs=QTabWidget()
        self.map_view=ImageView()
        self.tabs.addTab(self.map_view,"Abweichungen auf Karte")
        raw=QWidget();raw_layout=QHBoxLayout(raw)
        self.source_selectors=[];self.source_views=[]
        for _ in range(2):
            panel=QWidget();layout=QVBoxLayout(panel)
            combo=QComboBox();view=ImageView()
            layout.addWidget(combo);layout.addWidget(view,1)
            self.source_selectors.append(combo);self.source_views.append(view)
            combo.currentIndexChanged.connect(self.show_sources)
            raw_layout.addWidget(panel,1)
        self.tabs.addTab(raw,"Zwei Rohbilder vergleichen")
        self.crops=ImageView();self.crops.load(self.directory/"reference_sources.png")
        self.tabs.addTab(self.crops,"Alle Referenzausschnitte")
        split.addWidget(self.tabs)
        side=QWidget();side.setMinimumWidth(380);side.setMaximumWidth(450)
        layout=QVBoxLayout(side)
        self.table=QTableWidget(len(self.landmarks),4)
        self.table.setHorizontalHeaderLabels(["ID","Typ","Bilder","Max. px"])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for row,landmark in enumerate(self.landmarks):
            values=[landmark["landmark_id"],"Boden" if landmark["surface"]=="ground" else "erhoeht",
                    str(len(landmark["observations"])),f"{landmark['max_pair_gap_px']:.2f}"]
            for column,value in enumerate(values):self.table.setItem(row,column,QTableWidgetItem(value))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table,1)
        self.details=QTextEdit();self.details.setReadOnly(True)
        layout.addWidget(self.details,2)
        fit=QPushButton("Ansichten einpassen");fit.clicked.connect(self.fit_views)
        layout.addWidget(fit)
        split.addWidget(side);split.setStretchFactor(0,1)
        root.addWidget(split,1)
        root.addWidget(QLabel("Mausrad: Zoom · Ziehen: verschieben · Punkte stammen aus Rohbildern; keine Korrektur an diese Referenzen angepasst"))
        self.table.itemSelectionChanged.connect(self.select_landmark)
        self.table.selectRow(0)

    def selected(self):
        row=self.table.currentRow()
        return self.landmarks[row] if 0 <= row < len(self.landmarks) else None

    def select_landmark(self):
        landmark=self.selected()
        if landmark is None:return
        self.map_view.load(self.directory/"reference_disagreement.png")
        for obs in landmark["observations"]:
            x,y=obs["map_point"]
            self.map_view.scene().addEllipse(x-12,y-12,24,24,QPen(QColor("#ffd000"),2))
        for combo in self.source_selectors:
            combo.blockSignals(True);combo.clear()
            for i,obs in enumerate(landmark["observations"]):
                combo.addItem(f"Quellframe {obs['source_frame_index']}",i)
            combo.blockSignals(False)
        self.source_selectors[1].setCurrentIndex(len(landmark["observations"])-1)
        self.show_sources()
        pairs=[p for p in self.report["pairs"] if p["landmark_id"]==landmark["landmark_id"]]
        lines=[f"{landmark['landmark_id']} · {landmark['label']}","",
               f"Maximale Paardifferenz: {landmark['max_pair_gap_px']:.2f} Kartenpixel",
               f"Erstes/letztes Referenzbild: {landmark['long_baseline_gap_px']:.2f} Kartenpixel",
               f"Deklarierte Markierungstoleranz: ±{self.report['marking_tolerance_working_px']:g} px je Arbeitsbildachse",
               "Kein gemessenes Konfidenzintervall.","","Paarvergleiche:"]
        for pair in pairs:
            lines.append(f"{pair['source_a']} → {pair['source_b']}: {pair['gap_map_px']:.2f} px; Budget {pair['declared_pair_tolerance_px']:.2f} px")
        lines.extend(["","Abweichung kann Markierung, Registrierung und Szenentiefe enthalten.",
                      "Daraus allein laesst sich keine reine Kameradrift oder reale Bodengenauigkeit bestimmen."])
        self.details.setPlainText("\n".join(lines))

    def show_sources(self):
        landmark=self.selected()
        if landmark is None:return
        for combo,view in zip(self.source_selectors,self.source_views):
            index=combo.currentData()
            if index is None:continue
            obs=landmark["observations"][index]
            view.load(self.map_directory/f"frame_{obs['image_id']:02d}.png")
            x,y=obs["working_point"]
            pen=QPen(QColor("#ffe000"),1)
            view.scene().addLine(x-10,y,x+10,y,pen)
            view.scene().addLine(x,y-10,x,y+10,pen)
            tolerance=self.report["marking_tolerance_working_px"]
            view.scene().addRect(x-tolerance,y-tolerance,2*tolerance,2*tolerance,pen)
            # Start zoomed around the raw landmark, without suggesting another
            # frame's homography-projected location as an annotation.
            view.scale(2,2)
            view.centerOn(QPointF(x,y))

    def fit_views(self):
        for view in [self.map_view,self.crops,*self.source_views]:view.fit()


def show_quality(map_directory,quality_directory,check=False):
    app=QApplication.instance() or QApplication([])
    widget=MapQualityViewer(map_directory,quality_directory)
    widget.show();app.processEvents()
    if check:
        from PySide6.QtTest import QTest
        observations=0
        for row,landmark in enumerate(widget.landmarks):
            item=widget.table.item(row,0)
            QTest.mouseClick(widget.table.viewport(),Qt.LeftButton,pos=widget.table.visualItemRect(item).center())
            app.processEvents()
            assert landmark["landmark_id"] in widget.details.toPlainText()
            for combo in widget.source_selectors:
                for index in range(combo.count()):
                    combo.setCurrentIndex(index);app.processEvents();observations+=1
            for tab in range(widget.tabs.count()):
                widget.tabs.setCurrentIndex(tab);app.processEvents()
        widget.table.selectRow(len(widget.landmarks)-1)
        widget.select_landmark()
        widget.tabs.setCurrentIndex(1);app.processEvents();widget.show_sources()
        widget.grab().save(str(Path(quality_directory)/"viewer_raw_comparison.png"))
        widget.tabs.setCurrentIndex(0);app.processEvents()
        widget.grab().save(str(Path(quality_directory)/"viewer_gui.png"))
        (Path(quality_directory)/"gui_check.json").write_text(json.dumps(dict(rendered=True,
            tabs_checked=widget.tabs.count(),landmarks_clicked=len(widget.landmarks),
            raw_selections_checked=observations,display="offscreen",reference_annotations_modified=False),indent=2)+"\n")
        widget.close()
        return 0
    return app.exec()
