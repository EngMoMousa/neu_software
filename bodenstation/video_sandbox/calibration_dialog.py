"""Frozen-frame editor for surveyed planar reference points."""

import cv2
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                              QDoubleSpinBox, QFileDialog, QGraphicsScene, QGraphicsView,
                              QHBoxLayout, QLabel, QPushButton, QTableWidget, QVBoxLayout)

from planar_calibration import PlanarCalibration


class ReferenceImage(QGraphicsView):
    pointClicked = Signal(float, float)

    def __init__(self, width, height):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.scene().setSceneRect(0, 0, width, height)
        self.item = self.scene().addPixmap(QPixmap())
        self.setMinimumSize(640, 230)
        self.setMaximumHeight(280)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            point = self.mapToScene(event.position().toPoint())
            if self.sceneRect().contains(point):
                self.pointClicked.emit(point.x(), point.y())
        super().mousePressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fitInView(self.sceneRect(), Qt.KeepAspectRatio)


class CalibrationDialog(QDialog):
    def __init__(self, frame, digest, frame_index, calibration=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bodenebene kalibrieren")
        self.resize(850, 780)
        self.frame = frame.copy()
        self.digest, self.frame_index = digest, frame_index
        self.reference_kind = "measured"
        self.calibration = None
        self.original_calibration = None
        self.original_payload = None
        self.filling = False
        height, width = frame.shape[:2]
        self.canvas_size = [width, height]
        layout = QVBoxLayout(self)
        instruction = QLabel("Zeile waehlen, zugehoerigen Bildpunkt anklicken und bekannte Bodenkoordinaten in Metern eingeben. "
                             "Mindestens 4 Referenzpunkte und 1 separater Kontrollpunkt auf derselben Ebene.")
        instruction.setWordWrap(True)
        layout.addWidget(instruction)
        self.image = ReferenceImage(width, height)
        self.image.pointClicked.connect(self.set_image_point)
        layout.addWidget(self.image)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Typ", "Bild x [px]", "Bild y [px]", "Boden X [m]", "Boden Y [m]"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(180)
        self.table.currentCellChanged.connect(lambda *_: self.redraw())
        layout.addWidget(self.table)
        actions = QHBoxLayout()
        for title, callback in (("Referenz hinzufuegen", lambda: self.add_row("reference")),
                                ("Kontrolle hinzufuegen", lambda: self.add_row("control")),
                                ("Zeile entfernen", self.remove_row)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            actions.addWidget(button)
        layout.addLayout(actions)
        self.fixed_camera = QCheckBox("Kamera und Referenzebene bleiben waehrend des Videos unveraendert.")
        self.fixed_camera.toggled.connect(self.refresh)
        layout.addWidget(self.fixed_camera)
        tolerance_row = QHBoxLayout()
        tolerance_row.addWidget(QLabel("Zulaessiger Referenz-/Kontrollfehler [m]"))
        self.tolerance = QDoubleSpinBox()
        self.tolerance.setDecimals(4)
        self.tolerance.setRange(.0001, 1000)
        self.tolerance.setValue(.05)
        self.tolerance.valueChanged.connect(self.refresh)
        tolerance_row.addWidget(self.tolerance)
        layout.addLayout(tolerance_row)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setMinimumHeight(45)
        layout.addWidget(self.feedback)
        files = QHBoxLayout()
        load = QPushButton("Kalibrierung laden")
        save = QPushButton("Kalibrierung speichern")
        load.clicked.connect(self.load_file)
        save.clicked.connect(self.save_file)
        files.addWidget(load)
        files.addWidget(save)
        layout.addLayout(files)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Uebernehmen")
        self.buttons.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        if calibration is not None:
            self.set_calibration(calibration)
        else:
            self.filling = True
            for x, y in ((.1, .9), (.9, .9), (.9, .1), (.1, .1)):
                self.add_row("reference", [x*(width-1), y*(height-1), 0, 0])
            self.add_row("control", [(width-1)/2, (height-1)/2, 0, 0])
            self.filling = False
        self.table.setCurrentCell(0, 1)
        self.refresh()

    def add_row(self, role, values=None):
        if self.table.rowCount() >= 100:
            return
        was_filling = self.filling
        self.filling = True
        index = self.table.rowCount()
        self.table.insertRow(index)
        combo = QComboBox()
        combo.addItem("Referenz", "reference")
        combo.addItem("Kontrolle", "control")
        combo.setCurrentIndex(0 if role == "reference" else 1)
        combo.currentIndexChanged.connect(self.refresh)
        self.table.setCellWidget(index, 0, combo)
        for column, value in enumerate(values or [0, 0, 0, 0], 1):
            spin = QDoubleSpinBox()
            spin.setDecimals(4)
            spin.setRange(0, self.canvas_size[column-1]-1) if column <= 2 else spin.setRange(-1000000, 1000000)
            spin.setValue(value)
            spin.valueChanged.connect(self.refresh)
            self.table.setCellWidget(index, column, spin)
        self.table.setCurrentCell(index, 1)
        self.filling = was_filling
        if not self.filling:
            self.refresh()

    def remove_row(self):
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())
            self.refresh()

    def set_image_point(self, x, y):
        row = self.table.currentRow()
        if row < 0:
            return
        self.filling = True
        self.table.cellWidget(row, 1).setValue(x)
        self.table.cellWidget(row, 2).setValue(y)
        self.filling = False
        self.refresh()

    def payload(self):
        points = {"reference": [], "control": []}
        for row in range(self.table.rowCount()):
            points[self.table.cellWidget(row, 0).currentData()].append(
                [self.table.cellWidget(row, column).value() for column in range(1, 5)])
        return {"schema_version": 1, "camera_fixed": self.fixed_camera.isChecked(),
                "reference_kind": self.reference_kind, "canvas_size": self.canvas_size,
                "video_sha256": self.digest, "reference_frame_index": self.frame_index,
                "max_error_m": self.tolerance.value(),
                "reference_points": points["reference"], "control_points": points["control"]}

    def refresh(self, *_):
        if self.filling or not hasattr(self, "buttons"):
            return
        try:
            payload = self.payload()
            self.calibration = self.original_calibration if payload == self.original_payload else PlanarCalibration(payload)
            label = "SYNTHETISCHE DEMO" if self.reference_kind == "synthetic" else "Lokale Bodenebene"
            self.feedback.setText(f"{label}: Kontrollfehler maximal {self.calibration.control_errors.max():.4f} m. "
                                  "Nur Punkte innerhalb der Referenzflaeche werden umgerechnet.")
        except ValueError as exc:
            self.calibration = None
            self.feedback.setText(str(exc))
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(self.calibration is not None)
        self.redraw()

    def redraw(self):
        if self.filling:
            return
        output = self.frame.copy()
        for row in range(self.table.rowCount()):
            x, y = (int(round(self.table.cellWidget(row, column).value())) for column in (1, 2))
            color = (0, 180, 255) if self.table.cellWidget(row, 0).currentData() == "reference" else (255, 150, 0)
            cv2.circle(output, (x, y), 6 if row == self.table.currentRow() else 4, color, 2)
            cv2.putText(output, str(row+1), (x+8, max(14, y-6)), cv2.FONT_HERSHEY_SIMPLEX, .5, color, 2)
        rgb = cv2.cvtColor(output, cv2.COLOR_BGR2RGB)
        image = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy()
        self.image.item.setPixmap(QPixmap.fromImage(image))
        self.image.fitInView(self.image.sceneRect(), Qt.KeepAspectRatio)

    def set_calibration(self, calibration):
        calibration.validate_context(self.digest, self.canvas_size)
        self.filling = True
        self.reference_kind = calibration.data["reference_kind"]
        # Keep the original calibration frame as provenance when reopening a file.
        self.frame_index = calibration.data["reference_frame_index"]
        self.table.setRowCount(0)
        for role, pairs in (("reference", calibration.references), ("control", calibration.controls)):
            for pair in pairs:
                self.add_row(role, pair.tolist())
        self.fixed_camera.setChecked(True)
        self.tolerance.setValue(calibration.data["max_error_m"])
        self.filling = False
        self.original_calibration = calibration
        self.original_payload = self.payload()
        self.refresh()

    def load_file(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Kalibrierung laden", "", "JSON (*.json)")
        if filename:
            try:
                self.set_calibration(PlanarCalibration.load(filename))
            except (ValueError, OSError) as exc:
                self.feedback.setText(f"Kalibrierung nicht geladen: {exc}")

    def save_file(self):
        if self.calibration is None:
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Kalibrierung speichern", "kalibrierung.json", "JSON (*.json)")
        if filename:
            try:
                self.calibration.save(filename)
            except OSError as exc:
                self.feedback.setText(f"Kalibrierung nicht gespeichert: {exc}")
