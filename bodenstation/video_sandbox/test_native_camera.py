import hashlib
import threading
import time
import unittest

import numpy as np
from PySide6.QtWidgets import QApplication

from live_analysis import LiveAnalysisWidget
from live_frame_bridge import LatestFrames
from live_logging import diagnostic_hint
from native_camera import NativeCamera
from run_live_analysis import BASE, sandbox_args
from test_live_analysis import payload
from test_live_diagnostics import browser_report


class FakeCapture:
    def __init__(self, opened=True, read=None):
        self.opened, self.read_callback = opened, read
        self.released = False

    def isOpened(self):
        return self.opened

    def set(self, *args):
        return False  # Drivers may ignore ideal resolution/FPS requests.

    def read(self):
        return self.read_callback()

    def release(self):
        self.released = True


class NativeCameraTests(unittest.TestCase):
    def test_direct_camera_replaces_backlog_and_owns_a_copy_without_jpeg(self):
        store = LatestFrames(input_mode="mac-camera")
        frame = np.full((480, 640, 3), 22, np.uint8)
        start = time.monotonic()
        for index in range(3):
            store.accept_native(frame, "native-camera-A", index, start+index*.05, start)
        frame[:] = 0
        packet = store.take()
        self.assertEqual(packet.frame_index, 2)
        self.assertEqual(packet.source_kind, "mac_camera_native")
        self.assertTrue((packet.frame == 22).all())
        self.assertEqual(packet.frame_sha256, hashlib.sha256(packet.frame.tobytes()).hexdigest())
        self.assertEqual(packet.jpeg_sha256, "")
        self.assertIsNone(packet.encode_age_ms)
        self.assertEqual(store.status()["overwritten"], 2)

    def test_browser_cannot_replace_direct_camera_or_pollute_its_diagnosis(self):
        store = LatestFrames(input_mode="mac-camera")
        with self.assertRaisesRegex(ValueError, "Direkte Mac-Kamera"):
            store.accept(payload())
        store.browser_report(browser_report(visibility="hidden"))
        self.assertIsNone(store.status()["browser"])
        self.assertEqual(store.status()["ignored_browser_reports"], 1)
        store.camera_state("error", "Kamera-Freigabe fehlt")
        self.assertIn("Kamera-Freigabe fehlt", diagnostic_hint(store.status()))

    def test_worker_drains_30_fps_driver_and_samples_about_20_without_stretching(self):
        store = LatestFrames(input_mode="mac-camera")
        frame = np.full((720, 1280, 3), 22, np.uint8)
        index, clock = [0], [time.monotonic()]
        start = clock[0]
        def read():
            if index[0] >= 30:
                camera.stop()
                return False, None
            clock[0] = start+index[0]/30
            index[0] += 1
            return True, frame
        capture = FakeCapture(read=read)
        camera = NativeCamera(store, capture_factory=lambda _: capture, clock=lambda: clock[0])
        camera.run()
        self.assertEqual(index[0], 30)
        self.assertTrue(19 <= store.accepted <= 21)
        self.assertEqual(store.take().frame.shape, (360, 640, 3))
        self.assertTrue(capture.released)
        self.assertEqual(store.status()["camera"]["state"], "stopped")

    def test_denied_or_missing_camera_has_actionable_diagnosis_and_releases_driver(self):
        store = LatestFrames(input_mode="mac-camera")
        capture = FakeCapture(opened=False)
        camera = NativeCamera(store, capture_factory=lambda _: capture)
        camera.run()
        self.assertTrue(capture.released)
        self.assertEqual(store.accepted, 0)
        self.assertIn("macOS-Kamerafreigabe", store.status()["camera"]["error"])
        self.assertTrue(any(e["code"] == "CAMERA_ERROR" for e in store.diagnostics.since(0)))

    def test_stop_does_not_block_on_driver_and_late_open_is_released_without_frames(self):
        store = LatestFrames(input_mode="mac-camera")
        waiting, release = threading.Event(), threading.Event()
        capture = FakeCapture()
        def factory(_):
            waiting.set()
            release.wait(2)
            return capture
        camera = NativeCamera(store, capture_factory=factory)
        self.addCleanup(release.set)
        self.assertTrue(camera.start())
        self.assertTrue(waiting.wait(1))
        camera.stop()
        self.assertFalse(camera.start())  # Never open a second driver while the first is pending.
        release.set()
        camera.thread.join(1)
        self.assertFalse(camera.thread.is_alive())
        self.assertTrue(capture.released)
        self.assertEqual(store.accepted, 0)

    def test_failed_camera_read_is_logged_without_fabricating_frames(self):
        store = LatestFrames(input_mode="mac-camera")
        now = [0.]
        def read():
            now[0] += 3
            return False, None
        capture = FakeCapture(read=read)
        camera = NativeCamera(store, capture_factory=lambda _: capture, clock=lambda: now[0])
        camera.run()
        self.assertEqual(store.accepted, 0)
        self.assertEqual(store.status()["camera"]["state"], "error")
        self.assertIn("keine Bilder", store.status()["camera"]["error"])
        self.assertTrue(capture.released)


class NativeWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_native_frames_use_same_tracking_with_truthful_clock_and_raw_image_provenance(self):
        store = LatestFrames(input_mode="mac-camera")
        widget = LiveAnalysisWidget(sandbox_args(BASE / "profiles/live_white.json"), store)
        self.addCleanup(widget.close)
        frame = np.full((480, 640, 3), 22, np.uint8)
        frame[200:223, 150:191] = 245
        start = time.monotonic()
        for index in range(3):
            store.accept_native(frame, "native-widget-A", index, start+index*.05, start)
            widget.poll_frames()
        self.assertEqual(len(widget.classic_measurements), 1)
        for row in widget.classic_frame_records+widget.classic_measurements:
            self.assertEqual(row["source_kind"], "mac_camera_native")
            self.assertEqual(row["time_kind"], "local_monotonic_camera_read")
            self.assertEqual(row["frame_index_kind"], "camera_read_sequence")
            self.assertEqual(row["source_capture_time_available"], 0)
            self.assertEqual(row["received_pixel_format"], "BGR8")
            self.assertEqual(row["received_jpeg_sha256"], "")
        self.assertIn("direkt", widget.status_value_label.text())
        self.assertNotIn("Browser", widget.source_footer.text())
        store.camera_state("error", "Testfehler")
        widget.refresh_metrics(time.monotonic())
        self.assertIn("Kamerafehler", widget.status_value_label.text())

    def test_camera_stop_restart_and_error_retry_keep_the_ui_controls_usable(self):
        store = LatestFrames(input_mode="mac-camera")
        widget = LiveAnalysisWidget(sandbox_args(BASE / "profiles/live_white.json"), store)
        self.addCleanup(widget.close)
        from unittest.mock import Mock
        camera = Mock()
        widget.attach_camera(camera)
        widget.connect_button.click()
        camera.stop.assert_called_once()
        self.assertFalse(store.enabled)
        widget.connect_button.click()
        self.assertEqual(camera.start.call_count, 2)
        store.camera_state("error", "Testfehler")
        widget.refresh_metrics(time.monotonic())
        widget.connect_button.click()
        self.assertEqual(camera.start.call_count, 3)
        widget.close()
        camera.close.assert_called_once()
