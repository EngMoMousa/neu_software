import asyncio
import csv
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import av
import cv2
import numpy as np
from aiortc.mediastreams import MediaStreamError

from flight_archive import FlightSession


def frame(index=0, size=(80, 100)):
    image = np.random.default_rng(index).integers(0, 255, (*size, 3), dtype=np.uint8)
    value = av.VideoFrame.from_ndarray(image, format="bgr24")
    value.time_base, value.pts = Fraction(1, 90000), index * 3000
    return value, image


class FlightArchiveTests(unittest.TestCase):
    def test_every_frame_is_lossless_indexed_and_preview_is_playable_after_close(self):
        with tempfile.TemporaryDirectory() as root:
            session = FlightSession(Path(root) / "erste Flug", min_free_bytes=0)
            expected = []
            for index in range(9):
                value, image = frame(index)
                expected.append(image)
                self.assertTrue(session.recorder.submit(value, "stream-A", index, time.monotonic()))
            session.close(dict(test="synthetic"))
            status = json.loads((session.path / "session.json").read_text())
            self.assertTrue(status["finalized"])
            self.assertTrue(status["all_decoded_frames_saved"])
            self.assertEqual(status["capture"]["written"], 9)
            self.assertFalse((session.path / "NICHT_ABGESCHLOSSEN.txt").exists())
            with (session.path / "frames.csv").open() as source:
                rows = list(csv.DictReader(source))
            for index, row in enumerate(rows):
                path = session.path / row["path"]
                np.testing.assert_array_equal(cv2.imread(str(path)), expected[index])
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row["sha256"])
                self.assertEqual(int(row["source_frame_index"]), index)
            video = cv2.VideoCapture(str(next((session.path / "videos").glob("*.avi"))))
            decoded = 0
            while video.read()[0]:
                decoded += 1
            video.release()
            self.assertEqual(decoded, 9)
            self.assertTrue((session.path / "logs/diagnose.zip").is_file())
            session.diagnostics.close()

    def test_restart_creates_new_session_and_stream_changes_do_not_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            first = FlightSession(root, min_free_bytes=0)
            for stream in ("stream-A", "stream-B"):
                first.recorder.submit(frame()[0], stream, 0, time.monotonic())
            first.close()
            second = FlightSession(root, min_free_bytes=0)
            second.close()
            self.assertNotEqual(first.path, second.path)
            self.assertEqual(len(list((first.path / "frames").glob("*.png"))), 2)
            self.assertEqual(len(list((first.path / "videos").glob("*.avi"))), 2)
            self.assertFalse(second.status()["all_decoded_frames_saved"])
            first.diagnostics.close(); second.diagnostics.close()

    def test_backpressure_is_bounded_nonblocking_and_not_reported_as_complete(self):
        with tempfile.TemporaryDirectory() as root:
            session = FlightSession(root, queue_size=1, min_free_bytes=0)
            entered, release = threading.Event(), threading.Event()
            original = session.recorder.write_frame
            def slow(*args):
                entered.set(); release.wait(5)
                return original(*args)
            try:
                with patch.object(session.recorder, "write_frame", side_effect=slow):
                    session.recorder.submit(frame()[0], "a", 0, time.monotonic())
                    self.assertTrue(entered.wait(2))
                    started = time.monotonic()
                    for index in range(1, 21):
                        session.recorder.submit(frame(index)[0], "a", index, time.monotonic())
                    self.assertLess(time.monotonic() - started, 1.)
                    self.assertEqual(session.recorder.status()["queued"], 1)
                    self.assertEqual(session.recorder.status()["dropped"], 19)
                    release.set(); session.close()
                self.assertFalse(session.status()["all_decoded_frames_saved"])
                self.assertEqual(session.status()["capture"]["written"], 2)
                self.assertTrue(session.status()["errors"])
            finally:
                release.set(); session.close(); session.diagnostics.close()

    def test_write_failure_is_visible_and_completed_frames_remain_readable(self):
        with tempfile.TemporaryDirectory() as root:
            session = FlightSession(root, min_free_bytes=0)
            original = cv2.imencode
            def encoder(*args, **kwargs):
                if int(args[1][0, 0, 0]) == 77:
                    raise OSError("simulated full disk")
                return original(*args, **kwargs)
            with patch("flight_archive.cv2.imencode", side_effect=encoder):
                session.recorder.submit(frame()[0], "a", 0, time.monotonic())
                bad = av.VideoFrame.from_ndarray(np.full((80, 100, 3), 77, np.uint8), format="bgr24")
                session.recorder.submit(bad, "a", 1, time.monotonic())
                session.close()
            self.assertEqual(session.status()["capture"]["written"], 1)
            self.assertEqual(session.status()["capture"]["failed"], 1)
            self.assertFalse(session.status()["all_decoded_frames_saved"])
            self.assertIsNotNone(cv2.imread(str(session.path / "frames/000000000.png")))
            self.assertIn("simulated full disk", " ".join(session.status()["errors"]))
            session.diagnostics.close()

    def test_live_png_and_csv_are_flushed_before_session_close(self):
        with tempfile.TemporaryDirectory() as root:
            session = FlightSession(root, min_free_bytes=0)
            try:
                session.recorder.submit(frame()[0], "a", 0, time.monotonic())
                deadline = time.monotonic() + 3
                while not session.recorder.status()["written"] and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue((session.path / "NICHT_ABGESCHLOSSEN.txt").exists())
                self.assertIsNotNone(cv2.imread(str(session.path / "frames/000000000.png")))
                with (session.path / "frames.csv").open() as source:
                    self.assertEqual(len(list(csv.DictReader(source))), 1)
            finally:
                session.close(); session.diagnostics.close()

    def test_full_log_is_not_limited_by_normal_rotation(self):
        with tempfile.TemporaryDirectory() as root:
            session = FlightSession(root, min_free_bytes=0)
            for index in range(440):
                session.diagnostics.record("LONG_FLIGHT", "entry " + str(index), content="x" * 5000)
            session.close()
            path = session.path / "logs/live_analysis.jsonl"
            self.assertGreater(path.stat().st_size, 2_000_000)
            events = [json.loads(line) for line in path.read_text().splitlines()]
            self.assertEqual(sum(event["code"] == "LONG_FLIGHT" for event in events), 440)
            self.assertFalse(Path(str(path) + ".1").exists())
            session.diagnostics.close()

    def test_abrupt_process_exit_preserves_written_png_csv_and_incomplete_marker(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as root:
            code = '''
import os, sys, time
from fractions import Fraction
import av, numpy as np
from flight_archive import FlightSession
s=FlightSession(sys.argv[1],min_free_bytes=0)
f=av.VideoFrame.from_ndarray(np.full((80,100,3),91,np.uint8),format="bgr24")
f.pts=0; f.time_base=Fraction(1,90000)
s.recorder.submit(f,"synthetic",0,time.monotonic())
deadline=time.monotonic()+5
while s.recorder.status()["written"]<1 and time.monotonic()<deadline: time.sleep(.01)
os._exit(7 if s.recorder.status()["written"]==1 else 8)
'''
            result = subprocess.run([sys.executable, "-c", code, root], cwd=Path(__file__).parent, timeout=10)
            self.assertEqual(result.returncode, 7)
            path = next(Path(root).iterdir())
            self.assertTrue((path / "NICHT_ABGESCHLOSSEN.txt").exists())
            image = cv2.imread(str(path / "frames/000000000.png"))
            self.assertTrue(np.all(image == 91))
            with (path / "frames.csv").open() as source:
                self.assertEqual(len(list(csv.DictReader(source))), 1)


class FlightReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_archives_before_clock_rejection_and_analysis_rate_selection(self):
        from direct_webrtc import WebRTCSession
        from live_frame_bridge import LatestFrames
        with tempfile.TemporaryDirectory() as root:
            flight = FlightSession(root, min_free_bytes=0)
            store = LatestFrames(flight.diagnostics, input_mode="jetson-webrtc")
            store.flight_recorder = flight.recorder
            async def send(_):
                pass
            receiver = WebRTCSession(store, send)
            peer = object(); receiver.peer = peer
            values = []
            for pts in (None, 0, 0, 3000, 6000, 9000):
                value = frame()[0]; value.pts = pts; values.append(value)
            class Track:
                async def recv(self):
                    if not values:
                        raise MediaStreamError
                    return values.pop(0)
            try:
                await receiver.read_video(peer, Track())
                flight.close(store.status())
                self.assertEqual(flight.status()["capture"]["written"], 6)
                self.assertTrue(flight.status()["all_decoded_frames_saved"])
                self.assertLess(store.accepted, 6)
            finally:
                receiver.peer = None
                await receiver.close()
                flight.close(); flight.diagnostics.close()


class FlightMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv2.setNumThreads(1)

    def test_map_origin_reset_and_final_state_are_saved_inside_flight(self):
        from flight_mapping import FlightMapWorker
        from run_field_mapping_demo import make_scene
        from types import SimpleNamespace
        profile = json.loads((Path(__file__).parent / "profiles/field_blue.json").read_text())
        image = make_scene()[0][0]
        with tempfile.TemporaryDirectory() as root:
            flight = FlightSession(root, min_free_bytes=0)
            worker = FlightMapWorker(profile, flight, flight.diagnostics)
            worker.enabled = True
            try:
                worker.submit(SimpleNamespace(frame=image, stream_id="synthetic", frame_index=0,
                    media_time_seconds=0., source_kind="synthetic_field_scene"))
                self.wait(lambda: worker.snapshot() is not None)
                worker.command("origin", [100, 100])
                self.wait(lambda: worker.snapshot()["origin_anchor"] is not None)
                worker.command("reset")
                self.wait(lambda: worker.snapshot()["keyframes"] == 0)
                worker.close(); flight.close()
                reasons = [row["reason"] for row in flight.status()["maps"]]
                self.assertIn("periodisch", reasons)
                self.assertIn("ursprung", reasons)
                self.assertIn("vor_neuer_teilkarte", reasons)
                for saved in flight.status()["maps"]:
                    path = flight.path / saved["path"]
                    self.assertTrue((path / "mosaic.png").is_file())
                    self.assertTrue((path / "objects.csv").is_file())
                last = json.loads((flight.path / flight.status()["maps"][-1]["path"] / "summary.json").read_text())
                self.assertEqual(last["origin_anchor"], [100., 100.])
            finally:
                worker.close(); flight.close(); flight.diagnostics.close()

    def wait(self, predicate):
        deadline = time.monotonic() + 10
        while not predicate() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(predicate())

    def test_flight_widget_shutdown_saves_final_map_without_dialog(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from flight_mapping import FlightMappingWidget
        from live_frame_bridge import LatestFrames, LivePacket
        from run_live_analysis import sandbox_args, BASE
        from run_field_mapping_demo import make_scene
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as root:
            flight = FlightSession(root, min_free_bytes=0)
            store = LatestFrames(flight.diagnostics, input_mode="jetson-webrtc")
            widget = FlightMappingWidget(sandbox_args(BASE / "profiles/live_white.json"), store,
                BASE / "profiles/field_blue.json", flight)
            try:
                widget.show(); widget.field_worker.enabled = True
                image = make_scene()[0][0]
                packet = LivePacket(image, "synthetic", 0, 0., None, time.monotonic(), "", None,
                                    source_kind="synthetic_field_scene")
                widget.consume(packet)
                deadline = time.monotonic() + 10
                while widget.field_worker.snapshot() is None and time.monotonic() < deadline:
                    app.processEvents(); time.sleep(.01)
                widget.poll_field()
                self.assertIn(str(flight.path), widget.flight_label.text())
                widget.grab().save("/tmp/flight_archive_gui.png")
                widget.flight_finish_button.click(); flight.close(store.status())
                self.assertIn("abschluss", [row["reason"] for row in flight.status()["maps"]])
                self.assertFalse(widget.field_worker.thread.is_alive())
            finally:
                widget.shutdown(); widget.close(); app.processEvents()
                flight.close(); flight.diagnostics.close()

    def test_actual_h264_receiver_archives_before_gui_sampling(self):
        import re
        import select
        import shutil
        import subprocess
        from PySide6.QtWidgets import QApplication
        from direct_webrtc import DirectWebRTCReceiver
        from direct_webrtc_self_test import SyntheticSender
        from flight_mapping import FlightMappingWidget
        from live_frame_bridge import LatestFrames
        from run_live_analysis import sandbox_args, BASE
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        node = shutil.which("node") or str(Path.home() / ".local/bin/node")
        server = subprocess.Popen([node, str(BASE.parent / "signaling_server/signaling_server.js")],
            env=dict(os.environ, HOST="127.0.0.1", PORT="0"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        sender = widget = flight = None
        try:
            self.assertTrue(select.select([server.stdout], [], [], 5)[0])
            line = server.stdout.readline().decode()
            port = re.search(r"ws://127\.0\.0\.1:(\d+)", line).group(1)
            url = "ws://127.0.0.1:" + port
            with tempfile.TemporaryDirectory() as root:
                flight = FlightSession(root, min_free_bytes=0)
                store = LatestFrames(flight.diagnostics, input_mode="jetson-webrtc")
                store.flight_recorder = flight.recorder
                widget = FlightMappingWidget(sandbox_args(BASE / "profiles/live_white.json"), store,
                    BASE / "profiles/field_blue.json", flight)
                widget.attach_camera(DirectWebRTCReceiver(store, url))
                def wait_for(predicate):
                    deadline = time.monotonic() + 12
                    while not predicate() and time.monotonic() < deadline:
                        app.processEvents(); time.sleep(.005)
                    self.assertTrue(predicate())
                wait_for(lambda: store.status()["camera"]["state"] == "waiting")
                sender = SyntheticSender(url); sender.start()
                wait_for(lambda: widget.processed_total >= 30)
                sender.close(); widget.shutdown(); flight.close(store.status())
                self.assertIsNone(sender.error)
                self.assertTrue(flight.status()["all_decoded_frames_saved"])
                self.assertGreater(flight.status()["capture"]["written"], widget.processed_total)
                self.assertEqual(flight.status()["capture"]["written"], store.status()["transport"]["decoded_frames"])
                self.assertEqual(sender.codec, "video/H264")
                widget.close(); app.processEvents(); flight.diagnostics.close()
        finally:
            if sender: sender.close()
            if widget: widget.shutdown(); widget.close()
            if flight: flight.close(); flight.diagnostics.close()
            server.terminate(); server.wait(timeout=5); server.stdout.close()


if __name__ == "__main__":
    unittest.main()
