import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cv2
import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from reference_dialog import ReferenceDialog
from reference_evaluation import validate_annotations
from video_file_receiver import fit_frame_to_canvas


class ReferenceDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.video = Path(self.temporary.name)/"reference.avi"
        writer = cv2.VideoWriter(str(self.video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (640, 360))
        self.assertTrue(writer.isOpened())
        for index in range(6):
            frame = np.zeros((360, 640, 3), dtype=np.uint8)
            cv2.rectangle(frame, (50+20*index, 100), (65+20*index, 115), (255, 255, 255), -1)
            writer.write(frame)
        writer.release()
        self.dialog = ReferenceDialog(self.video, [640, 360], fit_frame_to_canvas)

    def tearDown(self):
        self.dialog.dirty = False
        self.dialog.reject()
        self.dialog.deleteLater()
        self.dialog = None
        self.app.processEvents()
        self.temporary.cleanup()

    def test_raw_frame_seek_does_not_create_automatic_references(self):
        self.assertEqual(self.dialog.samples, {})
        self.dialog.frame_spin.setValue(3)
        self.assertGreater(self.dialog.current_image[105, 115, 0], 200)
        self.assertLess(self.dialog.current_image[105, 55, 0], 50)
        self.assertEqual(self.dialog.samples, {})

    def test_manual_box_absence_and_uncertainty_remain_distinct(self):
        self.dialog.mark_visible(100, 100, 20, 10)
        self.dialog.frame_spin.setValue(2)
        self.dialog.mark_visibility("absent")
        self.dialog.frame_spin.setValue(4)
        self.dialog.mark_visibility("uncertain")
        rows = validate_annotations(self.dialog.payload(), self.dialog.digest, [640, 360], 6)
        self.assertEqual([row["visibility"] for row in rows], ["visible", "absent", "uncertain"])
        self.assertEqual((rows[0]["reference_x"], rows[0]["reference_y"]), (110, 110))
        self.assertNotIn("bbox", rows[1])

    def test_save_and_reload_preserve_source_and_manual_geometry(self):
        self.dialog.mark_visible(100, 100, 20, 10)
        path = Path(self.temporary.name)/"labels.json"
        with patch("reference_dialog.QFileDialog.getSaveFileName", return_value=(str(path), "")):
            self.assertTrue(self.dialog.save_file())
        self.assertFalse(self.dialog.dirty)
        self.dialog.samples.clear()
        self.dialog.load_annotations(path)
        self.assertEqual(self.dialog.samples[0]["bbox"], [100, 100, 20, 10])
        self.assertEqual(json.loads(path.read_text())["video_sha256"], self.dialog.digest)

    def test_wrong_video_annotations_are_rejected_without_replacing_current_labels(self):
        self.dialog.mark_visible(100, 100, 20, 10)
        data = dict(self.dialog.payload(), video_sha256="b"*64)
        path = Path(self.temporary.name)/"wrong.json"
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.dialog.load_annotations(path)
        self.assertEqual(self.dialog.samples[0]["bbox"], [100, 100, 20, 10])

    def test_close_cancel_preserves_unsaved_work(self):
        self.dialog.mark_visible(100, 100, 20, 10)
        with patch("reference_dialog.QMessageBox.question", return_value=QMessageBox.Cancel):
            self.dialog.reject()
        self.assertTrue(self.dialog.capture.isOpened())
        self.assertTrue(self.dialog.dirty)
        with patch("reference_dialog.QMessageBox.question", return_value=QMessageBox.Discard):
            self.dialog.reject()
        self.assertFalse(self.dialog.capture.isOpened())

    def test_mouse_drag_maps_view_coordinates_to_canvas(self):
        self.dialog.show()
        self.app.processEvents()
        self.dialog.view.zoom_by(2)
        self.dialog.view.centerOn(120, 115)
        self.app.processEvents()
        viewport = self.dialog.view.viewport()
        start = self.dialog.view.mapFromScene(QPointF(100, 100))
        end = self.dialog.view.mapFromScene(QPointF(140, 130))
        QTest.mousePress(viewport, Qt.LeftButton, pos=start)
        QTest.mouseMove(viewport, end)
        QTest.mouseRelease(viewport, Qt.LeftButton, pos=end)
        bbox = self.dialog.samples[0]["bbox"]
        for actual, expected in zip(bbox, [100, 100, 40, 30]):
            self.assertAlmostEqual(actual, expected, delta=2)

    def test_zoom_survives_scrollbar_layout_changes(self):
        self.dialog.show()
        self.app.processEvents()
        before = self.dialog.view.transform().m11()
        self.dialog.view.zoom_by(2)
        self.app.processEvents()
        self.assertAlmostEqual(self.dialog.view.transform().m11(), 2*before, delta=.01)
        self.dialog.view.fit_image()
        self.app.processEvents()
        self.assertAlmostEqual(self.dialog.view.transform().m11(), before, delta=.05)


if __name__ == "__main__":
    unittest.main()
