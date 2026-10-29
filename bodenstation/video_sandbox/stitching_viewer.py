"""Inspect the saved pixel mosaic and its registration evidence; no flight commands."""

import json
from pathlib import Path
import sys

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QGraphicsScene, QGraphicsView,
    QHBoxLayout, QLabel, QPushButton, QSplitter, QTextBrowser, QVBoxLayout, QWidget)


class ImageView(QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(Qt.darkGray)

    def load(self, path):
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            raise ValueError("Pruefbild konnte nicht geladen werden: "+str(path))
        self.scene().clear()
        self.scene().addPixmap(pixmap)
        self.scene().setSceneRect(QRectF(pixmap.rect()))
        self.fit()

    def fit(self):
        self.fitInView(self.sceneRect(), Qt.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def wheelEvent(self, event):
        factor = 1.2 if event.angleDelta().y() > 0 else 1/1.2
        if .05 < self.transform().m11()*factor < 20:
            self.scale(factor, factor)


class StitchingViewer(QWidget):
    def __init__(self, directory):
        super().__init__()
        self.directory = Path(directory)
        self.summary = json.loads((self.directory/"summary.json").read_text())
        self.setWindowTitle("Bodenstation · Umgebungskarte aus Luftaufnahmen")
        self.resize(1300, 840)
        self.setMinimumSize(900, 580)
        self.setStyleSheet("QWidget {font-family: 'Arial'; font-size: 13px; color: #18334b; background: #f2f5f9;} QComboBox, QPushButton {background: white; padding: 7px; border: 1px solid #b9cbdc; border-radius: 4px;} QTextBrowser {background: white; border: 1px solid #d3dfeb; padding: 10px;}")
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 16)
        title = QLabel("Umgebungskarte")
        title.setStyleSheet("font-size: 27px; font-weight: bold;")
        root.addWidget(title)
        root.addWidget(QLabel("Offline-Stitching · Pixelkoordinaten · kein GPS-Bezug"))
        width, height = self.summary["canvas_size"]
        root.addWidget(QLabel(f"{self.summary['images']} Aufnahmen · Karte {width} × {height} px · gültige Fläche {self.summary['covered_area_relative_to_first']:.2f} × erste Aufnahme"))
        toolbar = QHBoxLayout()
        self.selector = QComboBox()
        for label, name in (("Gemeinsame Karte", "mosaic.png"), ("Aufnahmeflächen", "footprints.png"), ("Überdeckung", "coverage_preview.png")):
            self.selector.addItem(label, name)
        for index in range(self.summary["images"]):
            source_index = self.summary["provenance"]["frame_indices"][index]
            self.selector.addItem(f"Einzelbild {index} · Quellframe {source_index}", f"frame_{index:02d}.png")
        for index in range(1, self.summary["images"]):
            self.selector.addItem(f"Merkmalszuordnung {index} → {index-1}", f"matches_{index:02d}.jpg")
        toolbar.addWidget(self.selector, 1)
        fit = QPushButton("Einpassen")
        toolbar.addWidget(fit)
        root.addLayout(toolbar)
        splitter = QSplitter()
        self.image = ImageView()
        details = QTextBrowser()
        details.setMinimumWidth(260)
        details.setMaximumWidth(340)
        pair_text = "<br>".join(f"Bild {i} → {i-1}: {pair['inliers']} Inlier<br>Prüfpaare: Median {pair['held_out_median_error_px']:.2f} px" for i,pair in enumerate(self.summary["pairs"],1))
        details.setHtml("<h3>Was die Karte zeigt</h3><p>Überlappende Luftaufnahmen in einem gemeinsamen Bildkoordinatensystem. Mausrad: Zoom. Ziehen: verschieben.</p><h3>Prüfbilder</h3><p>Aufnahmeflächen zeigen die Lage der Einzelbilder. Die Überdeckung zeigt, wo mehrere Aufnahmen beitragen.</p><h3>Registrierung</h3><p>"+pair_text+"</p><h3>Grenzen</h3><p>Automatische Prüfpaare sind keine vermessenen Bodenreferenzen. Erhöhte Lampen und bewegte Objekte können Doppelkonturen erzeugen. Diese Ansicht ist kein entzerrtes Orthofoto und enthält noch keine Objekterkennung oder Flugsteuerung.</p>")
        splitter.addWidget(self.image)
        splitter.addWidget(details)
        splitter.setStretchFactor(0, 1)
        root.addWidget(splitter, 1)
        root.addWidget(QLabel("Ausrichtung des ersten Bilds · Pixel, keine Meter · keine Navigationsfreigabe"))
        self.selector.currentIndexChanged.connect(self.load_selected)
        fit.clicked.connect(self.image.fit)
        self.load_selected()

    def load_selected(self):
        self.image.load(self.directory/self.selector.currentData())


def show_results(directory, check=False):
    app = QApplication.instance() or QApplication([])
    viewer = StitchingViewer(directory)
    viewer.show()
    app.processEvents()
    if check:
        for index in range(viewer.selector.count()):
            viewer.selector.setCurrentIndex(index)
            app.processEvents()
        viewer.grab().save(str(Path(directory)/"viewer_matches.png"))
        viewer.selector.setCurrentIndex(0)
        app.processEvents()
        viewer.grab().save(str(Path(directory)/"viewer_gui.png"))
        (Path(directory)/"gui_check.json").write_text(json.dumps(dict(views_checked=viewer.selector.count(),
            rendered=True, display="offscreen", limitation="Software rendering check, not a real flight or human usability test"), indent=2)+"\n")
        viewer.close()
        return 0
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(show_results(Path(sys.argv[1])))
