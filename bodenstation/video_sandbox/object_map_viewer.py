"""Select color-object hypotheses on the pixel map and inspect their source observations."""

import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor,QPen
from PySide6.QtWidgets import (QAbstractItemView,QApplication,QComboBox,QHBoxLayout,QLabel,
    QHeaderView,QPushButton,QSplitter,QTableWidget,QTableWidgetItem,QTextEdit,QVBoxLayout,QWidget)

from stitching_viewer import ImageView


class SelectableMapView(ImageView):
    point_clicked = Signal(float, float)

    def mousePressEvent(self, event):
        self.press_position = event.position() if event.button() == Qt.LeftButton else None
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        start = getattr(self, "press_position", None)
        point = self.mapToScene(event.position().toPoint())
        super().mouseReleaseEvent(event)
        if event.button() == Qt.LeftButton and start is not None and (event.position()-start).manhattanLength() <= 4:
            self.point_clicked.emit(point.x(), point.y())
        self.press_position = None


class ObjectMapViewer(QWidget):
    def __init__(self,directory):
        super().__init__()
        self.directory = Path(directory)
        self.report = json.loads((self.directory/"objects.json").read_text())
        self.summary = json.loads((self.directory/"summary.json").read_text())
        self.objects = self.report["objects"]
        self.setWindowTitle("Bodenstation · Objekte auf der Umgebungskarte")
        self.resize(1340,850)
        self.setMinimumSize(980,650)
        self.setStyleSheet("QWidget {font-family: 'Arial'; font-size: 13px; color: #18334b; background: #f2f5f9;} QComboBox, QPushButton {background: white; padding: 7px; border: 1px solid #b9cbdc; border-radius: 4px;} QTableWidget,QTextEdit {background: white; border: 1px solid #d3dfeb;}")
        root = QVBoxLayout(self)
        root.setContentsMargins(20,20,20,16)
        title = QLabel("Objekte auf der Umgebungskarte")
        title.setStyleSheet("font-size: 25px; font-weight: bold;")
        root.addWidget(title)
        kind = "SYNTHETISCHER KONTROLLVERSUCH · keine echten Eimeraufnahmen" if self.report["dataset_kind"] == "synthetic_controlled" else "UNGEPRÜFTE FARBKANDIDATEN · keine bestätigte Objekterkennungsgenauigkeit"
        banner = QLabel(kind)
        banner.setStyleSheet("font-weight: bold; color: #9a5700;")
        root.addWidget(banner)
        root.addWidget(QLabel(f"{self.summary['confirmed_objects']} mehrfach gesehene Farbziele · {self.summary['tentative_objects']} vorläufig · {self.summary['observations']} Einzelbeobachtungen"))
        toolbar = QHBoxLayout()
        self.selector = QComboBox()
        for label,name in (("Objektkarte","object_map.png"),("Alle Einzelbeobachtungen","observations_map.png"),("Grundkarte","base_map.png")):
            self.selector.addItem(label,name)
        for index in range(self.summary["images"]):
            self.selector.addItem(f"Quellbild {index} · Farberkennung",f"source_overlay_{index:02d}.png")
            for item in self.report["profile"]["classes"]:
                self.selector.addItem(f"Quellbild {index} · Maske {item['label']}",f"mask_{item['id']}_{index:02d}.png")
        toolbar.addWidget(self.selector,1)
        fit = QPushButton("Einpassen")
        toolbar.addWidget(fit)
        root.addLayout(toolbar)
        split = QSplitter()
        self.image = SelectableMapView()
        split.addWidget(self.image)
        panel = QWidget()
        panel.setMinimumWidth(410)
        panel.setMaximumWidth(460)
        layout = QVBoxLayout(panel)
        layout.addWidget(QLabel("Objekt auf Karte oder in Liste wählen"))
        self.table = QTableWidget(len(self.objects),4)
        self.table.setHorizontalHeaderLabels(["ID","Farbe","Status","Bilder"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        for row,obj in enumerate(self.objects):
            values = [obj["object_id"],obj["class_label"],"mehrfach" if obj["status"] == "confirmed" else "vorläufig",str(obj["views"])]
            for column,value in enumerate(values):
                self.table.setItem(row,column,QTableWidgetItem(value))
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        layout.addWidget(self.table,1)
        self.details = QTextEdit()
        self.details.setReadOnly(True)
        self.details.setMinimumHeight(220)
        layout.addWidget(self.details,1)
        split.addWidget(panel)
        split.setStretchFactor(0,1)
        root.addWidget(split,1)
        root.addWidget(QLabel("Pixelpositionen · Farbflaechen-Schwerpunkt · keine GPS-Koordinaten oder Flugbefehle"))
        self.selector.currentIndexChanged.connect(self.show_view)
        self.table.itemSelectionChanged.connect(self.show_object)
        self.image.point_clicked.connect(self.select_map_point)
        fit.clicked.connect(self.image.fit)
        self.show_view()
        if self.objects:
            self.table.selectRow(0)
        else:
            self.details.setPlainText("Keine passenden mehrfach bestaetigten Farbziele. Masken und Quellbilder pruefen.")

    def show_view(self):
        self.image.load(self.directory/self.selector.currentData())

    def select_map_point(self, x, y):
        if self.selector.currentData() != "object_map.png" or not self.objects:
            return
        candidates = sorted(((obj["map_point"][0]-x)**2+(obj["map_point"][1]-y)**2,index)
                            for index,obj in enumerate(self.objects))
        if candidates[0][0] <= 18**2:
            self.table.selectRow(candidates[0][1])
            self.show_object()

    def show_object(self):
        row = self.table.currentRow()
        if not 0 <= row < len(self.objects):
            return
        obj = self.objects[row]
        self.selector.setCurrentIndex(0)
        self.show_view()
        x,y = obj["map_point"]
        self.image.scene().addEllipse(x-18,y-18,36,36,QPen(QColor("#ffd000"),3))
        observations = [o for o in self.report["observations"] if o["object_id"] == obj["object_id"]]
        status = "in mehreren Bildern gesehen" if obj["status"] == "confirmed" else "vorläufig · nur ein Bild"
        lines = [f"{obj['object_id']} · {obj['class_label']}",f"Status: {status}",f"Kartenposition: ({x:.2f}, {y:.2f}) px",
                 f"Verschiedene Quellbilder: {obj['views']}",f"Max. beobachtete Streuung: {obj['max_observed_scatter_px']:.2f} px",
                 "Die Streuung ist keine vermessene Genauigkeit.","", "Einzelbeobachtungen:"]
        for o in observations:
            lines.append(f"Bild {o['image_id']} / Quellframe {o['source_frame_index']}: ({o['map_point'][0]:.2f}, {o['map_point'][1]:.2f}) px")
        lines.extend(["","Farbkandidat; die Objektart Eimer und ein Bodenkontaktpunkt sind nicht verifiziert."])
        self.details.setPlainText("\n".join(lines))


def show_result(directory,check=False):
    app = QApplication.instance() or QApplication([])
    widget = ObjectMapViewer(directory)
    widget.show()
    app.processEvents()
    if check:
        from PySide6.QtCore import QPointF
        from PySide6.QtTest import QTest

        for index in range(widget.selector.count()):
            widget.selector.setCurrentIndex(index)
            app.processEvents()
        for index in range(len(widget.objects)):
            widget.table.selectRow(index)
            app.processEvents()
            assert widget.objects[index]["object_id"] in widget.details.toPlainText()
        widget.selector.setCurrentIndex(0)
        for index,obj in enumerate(widget.objects):
            point = widget.image.mapFromScene(QPointF(*obj["map_point"]))
            QTest.mouseClick(widget.image.viewport(),Qt.LeftButton,pos=point)
            app.processEvents()
            assert widget.table.currentRow() == index
            assert obj["object_id"] in widget.details.toPlainText()
        if widget.objects:
            widget.table.selectRow(0)
        else:
            widget.selector.setCurrentIndex(0)
        app.processEvents()
        widget.grab().save(str(Path(directory)/"viewer_gui.png"))
        (Path(directory)/"gui_check.json").write_text(json.dumps(dict(rendered=True,views_checked=widget.selector.count(),
            object_selections_checked=len(widget.objects),map_click_selections_checked=len(widget.objects),
            display="offscreen",flight_commands_sent=0),indent=2)+"\n")
        widget.close()
        return 0
    return app.exec()
