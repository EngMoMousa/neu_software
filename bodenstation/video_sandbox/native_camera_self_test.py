"""Paced synthetic driver feeding the real native worker and Qt analysis."""

import json
import threading
import time

import cv2
import numpy as np

from native_camera import NativeCamera
from run_live_analysis import BASE
from run_demo import write_csv


def run_test(app, widget):
    output = BASE / "test_results/native_mac_camera"
    output.mkdir(parents=True, exist_ok=True)
    class SyntheticCapture:
        def __init__(self):
            self.count = 0
            self.released = False
            self.done = threading.Event()
        def isOpened(self):
            return True
        def set(self, *_):
            return False
        def read(self):
            time.sleep(1/30)
            if self.count >= 60:
                self.done.set()
                return False, None
            frame = np.full((480, 640, 3), 22, np.uint8)
            cv2.rectangle(frame, (150+self.count, 200), (190+self.count, 222), (245, 245, 245), -1)
            self.count += 1
            return True, frame
        def release(self):
            self.released = True
    capture = SyntheticCapture()
    camera = NativeCamera(widget.store, capture_factory=lambda _: capture)
    widget.attach_camera(camera)
    try:
        deadline = time.monotonic()+6
        while not capture.done.is_set() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.003)
        camera.close()
        app.processEvents()
        widget.poll_frames()
        if not capture.done.is_set() or not capture.released or widget.processed_total < 30 or len(widget.classic_measurements) < 28:
            raise RuntimeError("Synthetischer direkter Kameralauf hat unerwartet wenige Bilder verarbeitet.")
        if any(row["source_kind"] != "mac_camera_native" for row in widget.classic_frame_records+widget.classic_measurements):
            raise RuntimeError("Direkte Kameraquelle wurde im Export falsch gekennzeichnet.")
        widget.update_map_view(force=True)
        widget.refresh_metrics(time.monotonic())
        widget.grab().save(str(output / "live_gui.png"))
        write_csv(output / "frames.csv", widget.classic_frame_records)
        write_csv(output / "measurements.csv", widget.classic_measurements)
        widget.last_received = time.monotonic()-2
        widget.poll_frames()
        if not widget.stream_stale or widget.trajectory_points[-1] is not None:
            raise RuntimeError("Aktueller Kartenpunkt bleibt nach Kameraausfall stehen.")
        summary = dict(input="synthetic driver with a 1/30-second minimum read wait through actual background reader and Qt event loop",
            source_kind="mac_camera_native", input_frames=capture.count, processed=widget.processed_total,
            measurements=len(widget.classic_measurements), bridge=widget.store.status(),
            driver_released=capture.released, stream_gap_removes_current_point=True,
            limitations="Synthetic camera driver only; no real Mac camera, browser, AVFoundation, Jetson, accuracy or capture latency tested.")
        (output / "summary.json").write_text(json.dumps(summary, indent=2)+"\n")
        print(json.dumps(summary, indent=2), flush=True)
    finally:
        camera.close()
