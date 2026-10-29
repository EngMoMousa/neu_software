"""Paced real loopback HTTP + Qt pipeline check, with a synthetic 640x480 scene."""

import base64
import json
from pathlib import Path
import threading
import time
import urllib.request

import cv2
import numpy as np


def run_benchmark(app, widget, server, fps=20, seconds=4):
    output = Path(__file__).resolve().parent / "test_results/live_analysis"
    output.mkdir(parents=True, exist_ok=True)
    count = int(fps*seconds)
    failures = []
    ages = []
    original_consume = widget.consume

    def consume(packet):
        original_consume(packet)
        ages.append((time.monotonic()-packet.received_monotonic)*1000)

    widget.consume = consume
    # A textured background exercises contours without an unrelated huge target.
    rng = np.random.default_rng(17)
    background = rng.integers(15, 90, size=(480, 640, 3), dtype=np.uint8)

    def publish():
        beginning = time.monotonic()+.1
        try:
            for index in range(count):
                delay = beginning+index/fps-time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                frame = background.copy()
                x = 120+index*3
                cv2.rectangle(frame, (x, 210), (x+40, 233), (245, 245, 245), -1)
                ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if not ok:
                    raise RuntimeError("JPEG encoding failed")
                data = dict(stream_id="paced-synthetic-http", frame_index=index,
                    media_time_seconds=index/fps, presented_frames=None, encode_age_ms=0,
                    jpeg=base64.b64encode(jpeg).decode())
                request = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/frame",
                    json.dumps(data).encode(), headers={"Origin": "http://127.0.0.1:8081", "Content-Type": "application/json"})
                with urllib.request.urlopen(request, timeout=3) as response:
                    if response.status != 202:
                        raise RuntimeError(f"Frame rejected: {response.status}")
        except Exception as exc:
            failures.append(str(exc))

    thread = threading.Thread(target=publish, daemon=True)
    thread.start()
    deadline = time.monotonic()+seconds+5
    while (thread.is_alive() or widget.store.status()["pending"]) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.001)
    thread.join(timeout=.1)
    app.processEvents()
    if failures or thread.is_alive():
        raise RuntimeError(f"Paced benchmark failed: {failures or 'timeout'}")
    widget.refresh_metrics(time.monotonic())
    widget.update_map_view(force=True)
    processed = len(widget.classic_frame_records)
    summary = dict(source="synthetic textured 640x480 JPEGs over real loopback HTTP, Qt offscreen",
        target_fps=fps, seconds=seconds, sent=count, processed=processed,
        processed_fraction=processed/count, received=widget.store.status(),
        processing_ms_p50=round(float(np.percentile(widget.process_times, 50)), 2),
        processing_ms_p95=round(float(np.percentile(widget.process_times, 95)), 2),
        local_receipt_to_render_ms_p95=round(float(np.percentile(ages, 95)), 2),
        limitations="No browser capture/encoding, real display refresh or Jetson included; not an end-to-end latency or camera-FPS result.")
    (output / "performance.json").write_text(json.dumps(summary, indent=2)+"\n")
    widget.grab().save(str(output / "layout_1280.png"))
    widget.resize(1024, 700)
    for _ in range(3):
        app.processEvents()
    widget.update_map_view(force=True)
    widget.grab().save(str(output / "layout_1024.png"))
    print(json.dumps(summary, indent=2), flush=True)
    if processed < count*.9:
        raise RuntimeError("Paced local benchmark processed less than 90 percent of synthetic frames.")
