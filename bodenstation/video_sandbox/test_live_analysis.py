import base64
import copy
import json
import os
from pathlib import Path
import time
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cv2
import numpy as np
from PySide6.QtWidgets import QApplication

from live_frame_bridge import LatestFrames, start_bridge
from live_analysis import LiveAnalysisWidget
from run_live_analysis import sandbox_args


def payload(index=0, stamp=None, stream="camera-stream-A"):
    frame = np.full((480, 640, 3), 22, np.uint8)
    cv2.rectangle(frame, (150+index, 200), (190+index, 222), (245, 245, 245), -1)
    ok, jpeg = cv2.imencode(".jpg", frame)
    assert ok
    return dict(stream_id=stream, frame_index=index, media_time_seconds=index*.2 if stamp is None else stamp,
                presented_frames=index*6, encode_age_ms=1., jpeg=base64.b64encode(jpeg).decode())


class LatestFrameTests(unittest.TestCase):
    def test_backlog_is_replaced_by_latest_frame(self):
        store = LatestFrames()
        for i in range(3):
            store.accept(payload(i))
        self.assertEqual(store.take().frame_index, 2)
        self.assertIsNone(store.take())
        self.assertEqual(store.status()["overwritten"], 2)

    def test_time_and_counter_must_both_increase(self):
        store = LatestFrames()
        store.accept(payload(1))
        for values in (payload(1, .4), payload(2, .2), payload(0, .5)):
            with self.subTest(values=values["frame_index"]), self.assertRaises(ValueError):
                store.accept(values)
        self.assertEqual(store.status()["accepted"], 1)

    def test_old_stream_cannot_replace_new_stream_after_reconnect(self):
        store = LatestFrames()
        store.accept(payload(1))
        store.accept(payload(0, stream="camera-stream-B"))
        with self.assertRaisesRegex(ValueError, "beendeten"):
            store.accept(payload(2))
        self.assertEqual(store.take().stream_id, "camera-stream-B")

    def test_expired_pending_frame_is_never_processed(self):
        store = LatestFrames()
        packet = store.accept(payload())
        with patch("live_frame_bridge.time.monotonic", return_value=packet.received_monotonic+1):
            self.assertIsNone(store.take())
        self.assertEqual(store.status()["expired"], 1)

    def test_invalid_clock_ids_and_image_data_are_rejected(self):
        initial = payload()
        for fields in (dict(frame_index=True), dict(media_time_seconds=float("nan")),
                       dict(media_time_seconds=-1), dict(stream_id="bad"), dict(encode_age_ms=1001),
                       dict(jpeg="not base64!"), dict(jpeg=base64.b64encode(b"not JPEG").decode()),
                       dict(presented_frames=True)):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                LatestFrames().accept(dict(initial, **fields))

    def test_images_larger_than_receiver_canvas_are_rejected(self):
        _, jpeg = cv2.imencode(".jpg", np.zeros((480, 641, 3), np.uint8))
        with self.assertRaises(ValueError):
            LatestFrames().accept(dict(payload(), jpeg=base64.b64encode(jpeg).decode()))

    def test_stopped_analysis_rejects_frames_without_retaining_them(self):
        store = LatestFrames()
        store.accept(payload())
        store.enable(False)
        with self.assertRaises(ValueError):
            store.accept(payload(1))
        self.assertIsNone(store.take())

    def test_source_kind_is_validated_and_requires_new_stream_for_source_change(self):
        store = LatestFrames()
        store.accept(payload())
        with self.assertRaisesRegex(ValueError, "neuer Streamkennung"):
            store.accept(dict(payload(1), source_kind="browser_local_camera"))
        for kind in ("unknown", True, []):
            with self.assertRaises(ValueError):
                store.accept(dict(payload(1), source_kind=kind))
        packet = store.accept(dict(payload(0, stream="local-camera-B"), source_kind="browser_local_camera"))
        self.assertEqual(packet.source_kind, "browser_local_camera")
        self.assertEqual(store.status()["source_kind"], "browser_local_camera")
        self.assertIn("browser_local_camera", store.status()["supported_sources"])

    def test_receive_rate_reports_paced_frames_and_falls_to_zero_after_stall(self):
        store = LatestFrames()
        with patch("live_frame_bridge.time.monotonic", return_value=10):
            store.accept(payload())
        with patch("live_frame_bridge.time.monotonic", return_value=10.05):
            store.accept(payload(1))
            self.assertEqual(store.status()["receive_fps"], 20.)
        with patch("live_frame_bridge.time.monotonic", return_value=11):
            self.assertEqual(store.status()["receive_fps"], 0.)


class LiveHttpTests(unittest.TestCase):
    def setUp(self):
        self.store = LatestFrames()
        self.server = start_bridge(self.store, 0)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, origin="http://127.0.0.1:8081", method="POST", content_type="application/json", data=None):
        request = urllib.request.Request(self.url+"/frame", json.dumps(payload() if data is None else data).encode(),
            headers={"Origin": origin, "Content-Type": content_type}, method=method)
        return urllib.request.urlopen(request, timeout=2)

    def test_real_http_frame_is_accepted_and_health_counts_pending_slot(self):
        with self.request() as response:
            self.assertEqual(response.status, 202)
            self.assertEqual(response.headers["Access-Control-Allow-Origin"], "http://127.0.0.1:8081")
        with urllib.request.urlopen(self.url+"/health", timeout=2) as response:
            self.assertEqual(json.load(response)["pending"], 1)
        self.assertEqual(self.store.take().frame.shape, (480, 640, 3))

    def test_unrelated_browser_origin_and_non_json_posts_are_rejected(self):
        for options, expected in ((dict(origin="http://unrelated.invalid"), 403),
                                  (dict(content_type="text/plain"), 415)):
            with self.subTest(options=options), self.assertRaises(urllib.error.HTTPError) as caught:
                self.request(**options)
            self.assertEqual(caught.exception.code, expected)
        self.assertEqual(self.store.status()["accepted"], 0)

    def test_only_local_viewer_origin_gets_preflight_permission(self):
        with self.request(method="OPTIONS") as response:
            self.assertEqual(response.status, 204)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(origin="null", method="OPTIONS")
        self.assertEqual(caught.exception.code, 403)

    def test_invalid_payload_has_explicit_http_error_and_no_measurement(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request(data=[])
        self.assertEqual(caught.exception.code, 400)
        self.assertEqual(self.store.status()["accepted"], 0)


class LiveWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.store = LatestFrames()
        profile = Path(__file__).with_name("profiles") / "live_white.json"
        self.widget = LiveAnalysisWidget(sandbox_args(profile), self.store)
        self.addCleanup(self.widget.close)

    def feed(self, index, stamp=None, stream="camera-stream-A"):
        self.store.accept(payload(index, stamp, stream))
        self.widget.poll_frames()

    def test_existing_detector_tracker_and_export_receive_explicit_live_provenance(self):
        for i in range(3):
            self.feed(i)
        self.assertEqual(len(self.widget.classic_measurements), 1)
        row = self.widget.classic_measurements[0]
        self.assertEqual(row["source_kind"], "live_browser_webrtc")
        self.assertEqual(row["frame_index_kind"], "browser_sample_sequence")
        self.assertEqual(row["time_kind"], "browser_media_time")
        self.assertEqual(row["source_capture_time_available"], 0)
        self.assertEqual(row["video_file"], "")
        self.assertEqual(row["mapping_status"], "pixel_only")
        self.assertFalse(self.widget.calibration_load_button.isEnabled())

    def test_local_camera_uses_same_tracker_but_keeps_its_source_in_every_export_row(self):
        for index in range(3):
            self.store.accept(dict(payload(index), source_kind="browser_local_camera"))
            self.widget.poll_frames()
        self.assertEqual(len(self.widget.classic_measurements), 1)
        for row in self.widget.classic_frame_records+self.widget.classic_measurements:
            self.assertEqual(row["source_kind"], "browser_local_camera")
            self.assertEqual(row["source_capture_time_available"], 0)
            self.assertEqual(row["mapping_status"], "pixel_only")
        self.assertIn("Mac-Kamera", self.widget.status_value_label.text())
        self.assertIn("Mac-Kamera", self.widget.source_footer.text())
        self.assertNotIn("WebRTC", self.widget.source_footer.text())

    def test_new_target_detection_continues_to_consume_frames_without_pausing(self):
        with patch.object(self.widget, "set_paused") as pause:
            for index in range(8):
                self.feed(index)
            pause.assert_not_called()
        self.assertEqual(len(self.widget.classic_frame_records), 8)
        self.assertEqual(len(self.widget.classic_measurements), 6)
        self.assertEqual(self.widget.classic_frame_records[-1]["frame_index"], 7)
        self.assertTrue(self.store.status()["enabled"])
        self.assertFalse(self.widget.stream_stale)
        self.assertFalse(self.widget.manual_track_button.isEnabled())

    def test_stream_timeout_breaks_map_without_fabricating_a_frame_record(self):
        for i in range(3):
            self.feed(i)
        self.widget.last_received = time.monotonic()-2
        self.widget.poll_frames()
        self.assertTrue(self.widget.stream_stale)
        self.assertIsNone(self.widget.trajectory_points[-1])
        self.assertEqual(self.widget.latest_measurement_status, "stream_missing")
        self.assertEqual(len(self.widget.classic_frame_records), 3)

    def test_timeout_retains_last_image_with_warning_and_next_frame_recovers(self):
        for i in range(3):
            self.feed(i)
        original = self.widget.pixmap_item.pixmap().toImage()
        self.widget.last_received = time.monotonic()-2
        self.widget.poll_frames()
        stale = self.widget.pixmap_item.pixmap().toImage()
        self.assertEqual(stale.pixelColor(160, 210), original.pixelColor(160, 210))
        self.assertNotEqual(stale.pixelColor(0, 0), original.pixelColor(0, 0))
        self.assertTrue(self.widget.stream_stale)
        self.feed(3)
        self.assertFalse(self.widget.stream_stale)
        self.assertEqual(self.widget.pixmap_item.pixmap().toImage().pixelColor(0, 0), original.pixelColor(0, 0))
        self.assertEqual(len(self.widget.classic_frame_records), 4)

    def test_new_stream_resets_tracker_and_preserves_previous_export_rows(self):
        for i in range(3):
            self.feed(i)
        previous = copy.deepcopy(self.widget.classic_measurements)
        segment = previous[-1]["segment"]
        self.feed(0, 0., "camera-stream-B")
        self.assertEqual(self.widget.classic_measurements, previous)
        current = self.widget.classic_frame_records[-1]
        self.assertGreater(current["segment"], segment)
        self.assertEqual(current["track_status"], "acquiring")
        self.assertEqual(current["stream_id"], "camera-stream-B")

    def test_long_gap_in_same_stream_requires_explicit_target_reacquisition(self):
        for i in range(3):
            self.feed(i)
        self.feed(3, 1.4)
        self.assertEqual(self.widget.classic_frame_records[-1]["track_status"], "lost")
        self.assertEqual(self.widget.classic_frame_records[-1]["measured"], 0)
        self.widget.restart_classic_tracking()
        for i in range(4, 7):
            self.feed(i, 1.4+(i-3)*.2)
        self.assertEqual(self.widget.classic_frame_records[-1]["track_status"], "tracking")

    def test_workspace_fits_full_video_at_two_window_sizes_and_keeps_live_actions_visible(self):
        from PySide6.QtCore import QRectF
        self.widget.show()
        self.feed(0)
        for width, height in ((1280, 800), (1024, 700)):
            self.widget.resize(width, height)
            for _ in range(3):
                self.app.processEvents()
            self.widget.fit_video()
            mapped = self.widget.video_view.mapFromScene(self.widget.scene.sceneRect()).boundingRect()
            self.assertTrue(QRectF(self.widget.video_view.viewport().rect()).contains(QRectF(mapped)))
            for control in (self.widget.connect_button, self.widget.classic_settings_button,
                            self.widget.restart_classic_tracking_button, self.widget.save_measurements_button):
                self.assertTrue(control.isVisibleTo(self.widget))
            self.assertFalse(self.widget.video_file_button.isVisibleTo(self.widget))
            self.assertLessEqual(self.widget.map_label.geometry().bottom(), self.widget.position_label.geometry().top())

    def test_disabling_detection_does_not_present_previous_position_as_current(self):
        for i in range(3):
            self.feed(i)
        self.widget.classic_checkbox.setChecked(False)
        self.feed(3)
        self.widget.refresh_metrics(time.monotonic())
        self.assertEqual(self.widget.tracking_status_label.text(), "Erkennung ausgeschaltet")
        self.assertEqual(self.widget.position_label.text(), "Keine aktuelle Analyseposition")

    def test_frame_gap_and_recovery_are_recorded_and_export_contains_browser_evidence(self):
        from test_live_diagnostics import browser_report
        self.store.browser_report(dict(browser_report(), last_error="HTTP-Zeitlimit im Browser"))
        for i in range(3):
            self.feed(i)
        self.widget.last_received = time.monotonic()-2
        self.widget.poll_frames()
        self.assertTrue(any("HTTP-Zeitlimit" in line for line in self.widget.log_lines))
        self.feed(3)
        self.widget.drain_diagnostics()
        self.assertTrue(any("STREAM_RESUMED" in line for line in self.widget.log_lines))
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "diagnose.zip"
            self.widget.export_diagnostics(target)
            with zipfile.ZipFile(target) as archive:
                status = json.loads(archive.read("status.json"))
                self.assertEqual(status["bridge"]["browser"]["last_error"], "HTTP-Zeitlimit im Browser")
                self.assertIn(b'FRAME_GAP', archive.read("recent_events.jsonl"))
        self.assertEqual(len(self.widget.classic_frame_records), 4)

    def test_processing_exception_is_logged_and_explicitly_stops_the_analysis(self):
        self.store.accept(payload())
        with patch.object(self.widget, "update_frame", side_effect=RuntimeError("test processing failure")):
            self.widget.poll_frames()
        self.assertFalse(self.store.status()["enabled"])
        errors = [event for event in self.store.diagnostics.since(0) if event["code"] == "PROCESSING_ERROR"]
        self.assertEqual(len(errors), 1)
        self.assertIn("RuntimeError", errors[0]["details"]["traceback"])
        self.assertIn("Analysefehler", self.widget.status_value_label.text())


if __name__ == "__main__":
    unittest.main()
