"""Manual, detector-free annotation of visible hull boxes and target absence."""

import bisect
import json
import math
from pathlib import Path

import cv2
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPen, QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QGraphicsScene, QGraphicsView,
                              QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                              QRubberBand, QSpinBox, QVBoxLayout)

from reference_evaluation import file_digest, validate_annotations


class ReferenceView(QGraphicsView):
    boxSelected = Signal(float, float, float, float)

    def __init__(self, width, height):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.scene().setSceneRect(0, 0, width, height)
        self.setMinimumSize(640, 360)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.rubber = QRubberBand(QRubberBand.Rectangle, self.viewport())
        self.origin = None
        self.user_zoom = False

    def fit_image(self):
        self.user_zoom = False
        self.fitInView(self.sceneRect(), Qt.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.user_zoom:
            self.fit_image()

    def zoom_by(self, factor):
        if .2 < self.transform().m11()*factor < 32:
            self.user_zoom = True
            self.scale(factor, factor)

    def wheelEvent(self, event):
        factor = 1.25 if event.angleDelta().y() > 0 else .8
        self.zoom_by(factor)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.origin = event.position().toPoint()
            self.rubber.setGeometry(QRect(self.origin, self.origin))
            self.rubber.show()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.origin is not None:
            self.rubber.setGeometry(QRect(self.origin, event.position().toPoint()).normalized())
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.origin is not None and event.button() == Qt.LeftButton:
            start, end = self.mapToScene(self.origin), self.mapToScene(event.position().toPoint())
            self.origin = None
            self.rubber.hide()
            width, height = self.sceneRect().width(), self.sceneRect().height()
            x1, y1 = max(0, math.floor(min(start.x(), end.x()))), max(0, math.floor(min(start.y(), end.y())))
            x2, y2 = min(width, math.ceil(max(start.x(), end.x()))), min(height, math.ceil(max(start.y(), end.y())))
            if x2 > x1 and y2 > y1:
                self.boxSelected.emit(x1, y1, x2-x1, y2-y1)
        else:
            super().mouseReleaseEvent(event)


class ReferenceDialog(QDialog):
    def __init__(self, video_path, canvas_size, frame_transform, initial_frame=0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Videoreferenzen markieren")
        self.resize(980, 700)
        self.video_path = Path(video_path).expanduser().resolve()
        self.digest = file_digest(self.video_path)
        self.canvas_size = list(canvas_size)
        self.frame_transform = frame_transform
        self.capture = cv2.VideoCapture(str(self.video_path))
        self.frame_count = int(self.capture.get(cv2.CAP_PROP_FRAME_COUNT))
        self.fps = self.capture.get(cv2.CAP_PROP_FPS)
        if not self.capture.isOpened() or self.frame_count <= 0 or not math.isfinite(self.fps) or self.fps <= 0:
            self.capture.release()
            raise ValueError("Video konnte nicht mit gueltiger Framezahl und Bildrate geoeffnet werden.")
        self.samples = {}
        self.dirty, self.closing, self.saved_path = False, False, None
        self.extra_metadata = {}
        self.current_image = None
        self.sampling = sorted({round(i*(self.frame_count-1)/11) for i in range(12)})
        layout = QVBoxLayout(self)
        description = QLabel("Im Rohbild den sichtbaren Bootsrumpf umrahmen, ohne Mast und Kielwasser. "
                             "Messreferenz ist die untere Boxmitte. Mausrad: Zoom. "
                             "Keine Detektion wird als Referenz vorgeschlagen.")
        description.setWordWrap(True)
        layout.addWidget(description)
        self.view = ReferenceView(*canvas_size)
        self.view.boxSelected.connect(self.mark_visible)
        layout.addWidget(self.view, 1)
        navigation = QHBoxLayout()
        self.frame_spin = QSpinBox()
        self.frame_spin.setRange(0, self.frame_count-1)
        self.frame_spin.setValue(max(0, min(self.frame_count-1, initial_frame)))
        navigation.addWidget(QLabel("Quellframe"))
        navigation.addWidget(self.frame_spin)
        for title, callback in (("Vorige Stichprobe", lambda: self.next_sample(-1)),
                                ("Naechste Stichprobe", lambda: self.next_sample(1)),
                                ("Bild einpassen", self.view.fit_image)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            navigation.addWidget(button)
        layout.addLayout(navigation)
        markings = QHBoxLayout()
        for title, callback in (("Ziel nicht sichtbar", lambda: self.mark_visibility("absent")),
                                ("Nicht beurteilbar", lambda: self.mark_visibility("uncertain")),
                                ("Markierung entfernen", self.remove_mark)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            markings.addWidget(button)
        layout.addLayout(markings)
        author_row = QHBoxLayout()
        author_row.addWidget(QLabel("Herkunft der Markierungen"))
        self.annotator = QLineEdit("Manuelle lokale Sichtpruefung")
        self.annotator.textChanged.connect(self.mark_dirty)
        author_row.addWidget(self.annotator)
        layout.addLayout(author_row)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        files = QHBoxLayout()
        for title, callback in (("Referenzen laden", self.load_file), ("Referenzen speichern", self.save_file),
                                ("Schliessen", self.reject)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            files.addWidget(button)
        layout.addLayout(files)
        self.frame_spin.valueChanged.connect(self.show_frame)
        self.show_frame()

    def mark_dirty(self, *_):
        self.dirty = True
        self.update_feedback()

    def next_sample(self, direction):
        indices = sorted(set(self.sampling) | set(self.samples))
        current = self.frame_spin.value()
        position = bisect.bisect_right(indices, current) if direction > 0 else bisect.bisect_left(indices, current)-1
        self.frame_spin.setValue(indices[max(0, min(len(indices)-1, position))])

    def show_frame(self, *_):
        index = self.frame_spin.value()
        self.capture.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, frame = self.capture.read()
        if not ok or abs(self.capture.get(cv2.CAP_PROP_POS_FRAMES)-(index+1)) > .1:
            self.current_image = None
            self.view.scene().clear()
            self.feedback.setText("Quellframe konnte nicht eindeutig gelesen werden; keine Markierung moeglich.")
            return
        self.current_image = self.frame_transform(frame, *self.canvas_size)
        self.redraw()
        self.view.fit_image()

    def redraw(self):
        if self.current_image is None:
            return
        rgb = cv2.cvtColor(self.current_image, cv2.COLOR_BGR2RGB)
        image = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy()
        self.view.scene().clear()
        self.view.scene().addPixmap(QPixmap.fromImage(image))
        sample = self.samples.get(self.frame_spin.value())
        if sample and sample["visibility"] == "visible":
            x, y, width, height = sample["bbox"]
            pen = QPen(QColor("#00bfff"), 1.5)
            self.view.scene().addRect(x, y, width, height, pen)
            self.view.scene().addEllipse(x+width/2-2, y+height-2, 4, 4, pen)
        self.update_feedback()

    def mark_visible(self, x, y, width, height):
        if self.current_image is None:
            return
        self.samples[self.frame_spin.value()] = {"frame_index": self.frame_spin.value(),
            "visibility": "visible", "bbox": [x, y, width, height]}
        self.mark_dirty()
        self.redraw()

    def mark_visibility(self, visibility):
        if self.current_image is None:
            return
        self.samples[self.frame_spin.value()] = {"frame_index": self.frame_spin.value(), "visibility": visibility}
        self.mark_dirty()
        self.redraw()

    def remove_mark(self):
        if self.samples.pop(self.frame_spin.value(), None) is not None:
            self.mark_dirty()
            self.redraw()

    def update_feedback(self):
        if not hasattr(self, "feedback"):
            return
        sample = self.samples.get(self.frame_spin.value(), {})
        state = sample.get("visibility", "unmarkiert")
        save_state = "ungespeichert" if self.dirty else ("gespeichert" if self.saved_path else "noch keine Referenzdatei")
        self.feedback.setText(f"Frame {self.frame_spin.value()} / {self.frame_count-1}, "
            f"t={self.frame_spin.value()/self.fps:.3f} s: {state}. "
            f"{len(self.samples)} manuelle Stichproben; {save_state}. Keine Zwischenwerte werden interpoliert.")

    def payload(self):
        return dict(self.extra_metadata, schema_version=1, video_sha256=self.digest,
                    canvas_size=self.canvas_size, point_definition="hull_bbox_bottom_center",
                    annotator=self.annotator.text().strip(),
                    samples=[self.samples[index] for index in sorted(self.samples)])

    def load_annotations(self, path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        normalized = validate_annotations(data, self.digest, self.canvas_size, self.frame_count)
        self.samples = {sample["frame_index"]: {key: value for key, value in sample.items()
                        if key not in ("reference_x", "reference_y")} for sample in normalized}
        self.extra_metadata = {key: value for key, value in data.items()
                               if key not in ("schema_version", "video_sha256", "canvas_size", "point_definition", "annotator", "samples")}
        self.annotator.setText(data["annotator"])
        self.saved_path, self.dirty = Path(path), False
        self.show_frame()

    def load_file(self):
        if not self.maybe_save():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Referenzen laden", str(self.video_path.parent), "JSON (*.json)")
        if path:
            try:
                self.load_annotations(path)
            except (OSError, ValueError) as exc:
                self.feedback.setText(f"Referenzen nicht geladen: {exc}")

    def save_file(self):
        try:
            data = self.payload()
            validate_annotations(data, self.digest, self.canvas_size, self.frame_count)
        except ValueError as exc:
            self.feedback.setText(str(exc))
            return False
        default = self.saved_path or self.video_path.with_name(f"referenzen_{self.video_path.stem}.json")
        path, _ = QFileDialog.getSaveFileName(self, "Referenzen speichern", str(default), "JSON (*.json)")
        if not path:
            return False
        try:
            Path(path).write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
        except OSError as exc:
            self.feedback.setText(f"Referenzen nicht gespeichert: {exc}")
            return False
        self.saved_path, self.dirty = Path(path), False
        self.update_feedback()
        return True

    def maybe_save(self):
        if not self.dirty:
            return True
        answer = QMessageBox.question(self, "Ungespeicherte Referenzen", "Aenderungen vor dem Fortfahren speichern?",
                                     QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        return self.save_file() if answer == QMessageBox.Save else answer == QMessageBox.Discard

    def reject(self):
        if self.closing or self.maybe_save():
            self.closing = True
            self.capture.release()
            super().reject()

    def closeEvent(self, event):
        if self.closing or self.maybe_save():
            self.closing = True
            self.capture.release()
            super().reject()
            event.accept()
        else:
            event.ignore()
