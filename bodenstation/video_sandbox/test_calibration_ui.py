import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtWidgets import QApplication, QDialogButtonBox

from calibration_dialog import CalibrationDialog
from planar_calibration import PlanarCalibration, video_digest
from test_planar_calibration import example_payload
from video_file_receiver import VideoSandboxWidget, parse_args


class CalibrationUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_no_automatic_metric_calibration_from_blank_form(self):
        dialog = CalibrationDialog(np.zeros((360, 640, 3), dtype=np.uint8), "a"*64, 0)
        self.assertIsNone(dialog.calibration)
        self.assertFalse(dialog.buttons.button(QDialogButtonBox.Ok).isEnabled())
        dialog.fixed_camera.setChecked(True)
        self.assertIsNone(dialog.calibration)  # ground coordinates are deliberately not guessed
        dialog.close()

    def test_opening_existing_calibration_preserves_precision_and_id(self):
        calibration = PlanarCalibration(example_payload())
        dialog = CalibrationDialog(np.zeros((360, 640, 3), dtype=np.uint8), "a"*64, 10, calibration)
        self.assertEqual(dialog.calibration.calibration_id, calibration.calibration_id)
        self.assertEqual(dialog.frame_index, 0)
        dialog.table.setCurrentCell(0, 1)
        dialog.set_image_point(200, 300)
        self.assertIsNone(dialog.calibration)
        self.assertEqual(calibration.references[0, 0], 100)
        dialog.reject()

    def test_export_keeps_pixel_and_ground_values_with_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)/"source.bin"
            source.write_bytes(b"calibration context fixture")
            data = example_payload()
            data["video_sha256"] = video_digest(source)
            calibration = PlanarCalibration(data)
            with patch.object(sys, "argv", ["sandbox", "--video-file", str(source)]):
                widget = VideoSandboxWidget(parse_args())
            widget.apply_calibration(calibration)
            candidate = {"bbox": (200, 140, 10, 10), "center": (205, 145),
                         "measurement_point": (205, 150), "area": 100}
            widget.record_classic_measurement({"candidate": candidate, "roi": (100, 100, 500, 300),
                                               "frame_index": 12, "video_time_seconds": .5})
            row = widget.classic_measurements[0]
            self.assertAlmostEqual(row["ground_x_m"], 5.25)
            self.assertAlmostEqual(row["ground_y_m"], 7.5)
            self.assertEqual(row["measurement_x"], 205)
            self.assertEqual(row["ground_unit"], "synthetic_m")
            self.assertEqual(row["calibration_id"], calibration.calibration_id)
            widget.save_calibration_sidecar(Path(directory)/"measurements.csv")
            saved = json.loads((Path(directory)/"measurements.calibrations.json").read_text())
            self.assertIn(calibration.calibration_id, saved)
            widget.clear_calibration()
            widget.record_classic_measurement({"candidate": candidate})
            self.assertIsNone(widget.classic_measurements[-1]["ground_x_m"])
            self.assertEqual(widget.classic_measurements[0]["ground_unit"], "synthetic_m")
            widget.close()

    def test_cli_rejects_calibration_bound_to_another_video(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)/"different.bin"
            source.write_bytes(b"other source")
            calibration = Path(directory)/"calibration.json"
            PlanarCalibration(example_payload()).save(calibration)
            with patch.object(sys, "argv", ["sandbox", "--video-file", str(source), "--calibration", str(calibration)]):
                with patch("sys.stderr"), self.assertRaises(SystemExit):
                    parse_args()


if __name__ == "__main__":
    unittest.main()
