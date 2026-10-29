"""Synthetic checks: geometry and UI isolation, not real-video accuracy."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2
import numpy as np
from PySide6.QtWidgets import QApplication, QDialog

from classic_settings import SETTING_FIELDS, validate_settings
from video_file_receiver import ClassicBoatProcessor, ClassicSettingsDialog, VideoSandboxWidget, parse_args


class ClassicPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        with patch.object(sys, "argv", ["sandbox", "--no-yolo"]):
            self.args = parse_args()
        self.frame = np.zeros((360, 640, 3), dtype=np.uint8)
        # One valid target inside the ROI, one larger distractor outside it.
        cv2.rectangle(self.frame, (360, 150), (375, 180), (255, 255, 255), -1)
        cv2.rectangle(self.frame, (50, 50), (90, 90), (255, 255, 255), -1)

    def test_roi_rejects_distractor_and_measurement_has_expected_origin(self):
        _, diagnostics = ClassicBoatProcessor(self.args).process(self.frame, "overlay")
        self.assertEqual(diagnostics["candidate_count"], 1)
        self.assertEqual(diagnostics["roi"], (300, 0, 460, 360))
        mx, my = diagnostics["candidate"]["measurement_point"]
        self.assertEqual(mx, 368)
        self.assertEqual(my, 181)
        widget = VideoSandboxWidget(self.args)
        widget.record_classic_measurement(diagnostics)
        row = widget.classic_measurements[0]
        self.assertEqual((row["roi_measurement_x"], row["roi_measurement_y"]), (92, 179))
        self.assertEqual(row["classic_bright_min"], 145)
        widget.start_measurement_segment()
        self.assertEqual(len(widget.classic_measurements), 1)
        self.assertEqual(widget.trajectory_points, [])
        widget.close()

    def test_empty_and_colored_targets_are_rejected(self):
        processor = ClassicBoatProcessor(self.args)
        self.assertIsNone(processor.process(np.zeros_like(self.frame), "overlay")[1]["candidate"])
        colored = np.zeros_like(self.frame)
        cv2.rectangle(colored, (360, 150), (375, 180), (0, 255, 255), -1)
        self.assertIsNone(processor.process(colored, "overlay")[1]["candidate"])

    def test_invalid_profiles_are_rejected(self):
        defaults = {name: default for name, _, _, _, default in SETTING_FIELDS}
        for changes in ({"classic_roi_left": 80}, {"classic_roi_bottom": 0},
                        {"classic_min_area": 4000}, {"classic_bright_min": float("nan")},
                        {"classic_saturation_max": True}, {"classic_min_area": 2.5}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_settings(dict(defaults, **changes))
        with self.assertRaises(ValueError):
            validate_settings({})
        for changes in ({"classic_hue_min": 100, "classic_hue_max": 90},
                        {"classic_saturation_min": 200}, {"classic_max_aspect": .1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_settings(dict(defaults, **changes))

    def test_color_window_accepts_yellow_target_and_rejects_white_and_blue(self):
        self.args.classic_hue_min, self.args.classic_hue_max = 5, 50
        self.args.classic_saturation_min, self.args.classic_saturation_max = 20, 255
        frame = np.zeros_like(self.frame)
        cv2.rectangle(frame, (350, 150), (375, 165), (0, 220, 220), -1)
        cv2.rectangle(frame, (400, 180), (430, 200), (255, 255, 255), -1)
        cv2.rectangle(frame, (400, 100), (430, 120), (255, 0, 0), -1)
        _, diagnostics = ClassicBoatProcessor(self.args).process(frame, "overlay")
        self.assertEqual(diagnostics["candidate_count"], 1)
        self.assertLess(diagnostics["candidate"]["center"][0], 380)

    def test_original_profile_without_color_fields_keeps_white_filter(self):
        profile = {name: default for name, _, _, _, default in SETTING_FIELDS[:8]}
        validated = validate_settings(profile)
        self.assertEqual(validated["classic_hue_min"], 0)
        self.assertEqual(validated["classic_hue_max"], 179)
        self.assertEqual(validated["classic_saturation_min"], 0)
        self.assertEqual(validated["classic_max_aspect"], 3.2)
        self.assertEqual(validated["classic_refine_hull"], 0)

    def test_refinement_preserves_association_and_exports_seed_and_estimated_box(self):
        from classic_tracking import ClassicTargetTracker
        from test_hull_refinement import HullRefinementTests
        from video_file_receiver import fit_frame_to_canvas
        frame, _ = HullRefinementTests().scene()
        frame = fit_frame_to_canvas(frame, 640, 360)
        self.args.classic_roi_left, self.args.classic_roi_right = 0., 100.
        self.args.classic_hue_min, self.args.classic_hue_max = 5, 50
        self.args.classic_saturation_min, self.args.classic_saturation_max = 20, 255
        self.args.classic_max_aspect = 8.
        ordinary = ClassicTargetTracker()
        refined = ClassicTargetTracker()
        processor = ClassicBoatProcessor(self.args)
        for i in range(5):
            self.args.classic_refine_hull = 0
            _, before = processor.process(frame, "overlay", ordinary, i*.05)
            self.args.classic_refine_hull = 1
            _, after = processor.process(frame, "overlay", refined, i*.05)
            self.assertEqual((before["track_status"], before["track_id"]),
                             (after["track_status"], after["track_id"]))
            if before["candidate"]:
                self.assertEqual(before["candidate"]["measurement_point"],
                                 after["candidate"]["seed_measurement_point"])
        self.assertIsNotNone(after["candidate"])
        widget = VideoSandboxWidget(self.args)
        widget.record_classic_measurement(after)
        row = widget.classic_measurements[0]
        self.assertEqual(row["seed_measurement_x"], before["candidate"]["measurement_point"][0])
        self.assertEqual(row["measurement_bbox_w"], after["candidate"]["measurement_bbox"][2])
        self.assertEqual(row["refinement_status"], widget.classic_frame_records[0]["refinement_status"])
        widget.close()

    def test_preview_does_not_mutate_live_parameters(self):
        dialog = ClassicSettingsDialog(self.args, self.frame)
        dialog.controls["classic_bright_min"].setValue(200)
        self.assertEqual(self.args.classic_bright_min, 145)
        self.assertEqual(dialog.values()["classic_bright_min"], 200)
        self.assertIsNotNone(dialog.preview_label.pixmap())
        dialog.reject()

    def test_apply_starts_segment_and_preserves_old_measurements(self):
        widget = VideoSandboxWidget(self.args)
        _, diagnostics = widget.classic_processor.process(self.frame, "overlay")
        widget.record_classic_measurement(diagnostics)
        changed = {name: getattr(self.args, name) for name, *_ in SETTING_FIELDS}
        changed["classic_bright_min"] = 200
        with patch("video_file_receiver.ClassicSettingsDialog") as dialog_type:
            dialog_type.return_value.exec.return_value = QDialog.Accepted
            dialog_type.return_value.values.return_value = changed
            widget.edit_classic_settings()
        widget.record_classic_measurement(diagnostics)
        self.assertEqual([row["segment"] for row in widget.classic_measurements], [0, 1])
        self.assertEqual([row["classic_bright_min"] for row in widget.classic_measurements], [145, 200])
        self.assertEqual(len(widget.trajectory_points), 1)
        widget.close()

    def test_profile_roundtrip_and_rejection_of_invalid_file(self):
        dialog = ClassicSettingsDialog(self.args, self.frame)
        with tempfile.TemporaryDirectory() as directory:
            profile = str(Path(directory) / "profile.json")
            dialog.controls["classic_bright_min"].setValue(190)
            with patch("video_file_receiver.QFileDialog.getSaveFileName", return_value=(profile, "")):
                dialog.save_profile()
            dialog.reset_defaults()
            with patch("video_file_receiver.QFileDialog.getOpenFileName", return_value=(profile, "")):
                dialog.load_profile()
            self.assertEqual(dialog.values()["classic_bright_min"], 190)
            with patch.object(sys, "argv", ["sandbox", "--classic-profile", profile]):
                self.assertEqual(parse_args().classic_bright_min, 190)
            Path(profile).write_text('{"schema_version": 1, "parameters": {}}')
            with patch("video_file_receiver.QFileDialog.getOpenFileName", return_value=(profile, "")):
                dialog.load_profile()
            self.assertEqual(dialog.values()["classic_bright_min"], 190)
            self.assertIn("nicht geladen", dialog.feedback.text())
        dialog.close()

    def test_synthetic_video_runs_to_end_and_records_measurements(self):
        with tempfile.TemporaryDirectory() as directory:
            video = str(Path(directory) / "synthetic.avi")
            writer = cv2.VideoWriter(video, cv2.VideoWriter_fourcc(*"MJPG"), 30, (640, 360))
            self.assertTrue(writer.isOpened())
            for _ in range(12):
                writer.write(self.frame)
            writer.release()
            self.args.video_file = video
            self.args.loop = False
            widget = VideoSandboxWidget(self.args)
            widget.start_video()
            deadline = time.monotonic() + 8
            while widget.thread is not None and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            finished = widget.thread is None
            rows = list(widget.classic_measurements)
            widget.close()
            self.assertTrue(finished, "Video worker did not finish")
            self.assertEqual(len(widget.classic_frame_records), 12)
            self.assertEqual(len(rows), 9)  # first three frames confirm the target
            self.assertEqual(rows[0]["frame_index"], 3)
            self.assertEqual(rows[-1]["frame_index"], 11)
            self.assertAlmostEqual(rows[-1]["video_time_seconds"], 11 / 30)
            self.assertEqual(rows[-1]["video_file"], str(Path(video).resolve()))

    def test_missing_frames_break_lines_and_smoothing(self):
        widget = VideoSandboxWidget(self.args)
        widget.trajectory_points = [(310, 100), (320, 110), None, (420, 250), (430, 260)]
        self.assertEqual(widget.trajectory_segments(), [[(310, 100), (320, 110)], [(420, 250), (430, 260)]])
        widget.trajectory_checkbox.setChecked(True)
        image = np.zeros_like(self.frame)
        widget.draw_trajectory(image)
        self.assertTrue(image[105, 315].any())
        self.assertFalse(image[180, 375].any())
        widget.trajectory_points.append(None)
        map_image = widget.build_map_frame(640, 360)
        self.assertFalse(np.any(np.all(map_image == (0, 0, 220), axis=2)))
        widget.close()

    def test_frame_skip_and_video_loop_preserve_source_clock_and_reset_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            video = str(Path(directory) / "loop.avi")
            writer = cv2.VideoWriter(video, cv2.VideoWriter_fourcc(*"MJPG"), 30, (640, 360))
            self.assertTrue(writer.isOpened())
            for _ in range(12):
                writer.write(self.frame)
            writer.release()
            self.args.video_file, self.args.frame_skip, self.args.loop = video, 2, True
            widget = VideoSandboxWidget(self.args)
            widget.start_video()
            deadline = time.monotonic() + 8
            stop_sent = False
            while widget.thread is not None and time.monotonic() < deadline:
                self.app.processEvents()
                if not stop_sent and any(row["loop"] == 1 for row in widget.classic_measurements):
                    widget.stop_video()
                    stop_sent = True
                time.sleep(.01)
            finished = widget.thread is None
            records = list(widget.classic_frame_records)
            measurements = list(widget.classic_measurements)
            widget.close()
            self.assertTrue(finished)
            self.assertTrue(stop_sent)
            self.assertEqual([row["frame_index"] for row in records if row["loop"] == 0], [0, 2, 4, 6, 8, 10])
            self.assertEqual(next(row for row in records if row["loop"] == 1)["frame_index"], 0)
            for row in records:
                self.assertAlmostEqual(row["video_time_seconds"], row["frame_index"] / 30)
            identities = [{row["track_id"] for row in measurements if row["loop"] == loop} for loop in (0, 1)]
            self.assertEqual(identities, [{1}, {2}])


if __name__ == "__main__":
    unittest.main()
