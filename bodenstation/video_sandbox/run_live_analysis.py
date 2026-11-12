"""Start classical live analysis with browser, local-camera or direct WebRTC input."""

import argparse
import base64
import json
import hashlib
from datetime import datetime
import os
from pathlib import Path
import signal
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

from live_frame_bridge import LatestFrames, SUPPORTED_SOURCES, start_bridge
from live_logging import LiveDiagnostics

BASE = Path(__file__).resolve().parent


def sandbox_args(profile):
    import video_file_receiver
    previous = sys.argv
    sys.argv = [previous[0], "--no-yolo", "--no-loop", "--classic", "--classic-label", "Ziel",
                "--classic-profile", str(profile), "--display-width", "640", "--display-height", "480"]
    try:
        args = video_file_receiver.parse_args()
        # Video source environment variables cannot turn a live stream into a calibrated file.
        args.video_file = ""
        args.calibration = ""
        args.calibration_model = None
        return args
    finally:
        sys.argv = previous


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8082)
    parser.add_argument("--profile", default=str(BASE / "profiles/live_white.json"))
    parser.add_argument("--source", choices=("browser", "mac-camera", "jetson-webrtc"), default="browser")
    parser.add_argument("--field-mapping", action="store_true", help="Asynchrone Feldkarte mit festem Ursprung und Farbziel-Objektliste")
    parser.add_argument("--field-profile", default=str(BASE / "profiles/field_blue.json"))
    parser.add_argument("--flight-dir", help="Flugsitzung mit allen dekodierten Jetson-Bildern, Kartenständen und Logs speichern")
    parser.add_argument("--signaling-url", default="ws://127.0.0.1:8080")
    parser.add_argument("--receiver-id", default="pcB-direct")
    parser.add_argument("--sender-id", default="pcA")
    parser.add_argument("--camera-index", type=int, default=0)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--self-test-source", choices=SUPPORTED_SOURCES, default="live_browser_webrtc",
                        help="Source metadata for synthetic HTTP/GUI test; does not open a camera")
    parser.add_argument("--benchmark", action="store_true", help="Paced synthetic 20-FPS HTTP/GUI test; no camera latency measurement")
    parser.add_argument("--log-dir", default=str(BASE / "logs"))
    options = parser.parse_args()
    if options.flight_dir and (not options.field_mapping or options.source != "jetson-webrtc" or options.self_test or options.benchmark):
        parser.error("--flight-dir benötigt --source jetson-webrtc --field-mapping ohne synthetischen Test.")
    if options.field_mapping and (options.self_test or options.benchmark):
        parser.error("Fuer den Feldkarten-Kontrollversuch run_field_mapping_demo.py verwenden.")
    if options.self_test_source != "live_browser_webrtc" and not options.self_test:
        parser.error("--self-test-source ist nur mit --self-test verwendbar.")
    if options.camera_index < 0 or (options.benchmark and options.source != "browser"):
        parser.error("Kameraindex muss positiv sein; --benchmark ist nur fuer den Browsereingang vorgesehen.")
    if options.self_test or options.benchmark:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if options.field_mapping:
        import cv2
        cv2.setNumThreads(1)
    return run_window(options)


def run_window(options):
    session = None
    if options.flight_dir:
        from flight_archive import FlightSession
        session = FlightSession(options.flight_dir)
        try:
            session.provenance(vars(options), options.field_profile)
            return run_application(options, session, session.diagnostics)
        except BaseException as exc:
            session.error("Flugsitzung abgebrochen: " + str(exc))
            raise
        finally:
            session.close(getattr(session, "receiver_status", None))
            session.diagnostics.close()
    return run_application(options)


def run_application(options, session=None, diagnostics=None):
    path = Path(options.log_dir) / f"live_analysis_{datetime.now(ZoneInfo('Europe/Berlin')):%Y%m%d_%H%M%S}_{os.getpid()}.jsonl"
    diagnostics = diagnostics or LiveDiagnostics(path)
    diagnostics.record("SESSION_STARTED", "Liveanalyse-Diagnose gestartet.",
        synthetic=options.self_test or options.benchmark, input_mode=options.source,
        fingerprints={name: hashlib.sha256((BASE / name).read_bytes()).hexdigest()
                      for name in ("live_analysis.py", "live_frame_bridge.py", "live_logging.py", "live_layout.py", "native_camera.py", "direct_webrtc.py")})
    store = LatestFrames(diagnostics, input_mode=options.source)
    if session:
        store.flight_recorder = session.recorder
        print("Flugordner: " + str(session.path), flush=True)
    try:
        return start_application(options, store, session, diagnostics)
    finally:
        if session:
            session.receiver_status = store.status()
        else:
            diagnostics.close()


def start_application(options, store, session, diagnostics):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from live_analysis import LiveAnalysisWidget
    server = widget = None
    try:
        server = start_bridge(store, 0 if options.self_test or options.benchmark else options.port) if options.source == "browser" else None
        app = QApplication.instance() or QApplication([])
        if options.field_mapping:
            if session:
                from flight_mapping import FlightMappingWidget
                widget = FlightMappingWidget(sandbox_args(Path(options.profile)),store,Path(options.field_profile),session)
            else:
                from live_field_mapping import FieldMappingLiveWidget
                widget = FieldMappingLiveWidget(sandbox_args(Path(options.profile)),store,Path(options.field_profile))
            diagnostics.record("FIELD_MAP_MODE", "Asynchrone Feldkarte bereit. Kartierung starten und Bodenursprung waehlen.",
                field_profile_sha256=hashlib.sha256(Path(options.field_profile).read_bytes()).hexdigest(),
                code_sha256={name:hashlib.sha256((BASE/name).read_bytes()).hexdigest() for name in ("field_mapping.py","live_field_mapping.py","run_live_analysis.py")})
        else:
            widget = LiveAnalysisWidget(sandbox_args(Path(options.profile)), store)
        widget.show()
        if server:
            print(f"Liveanalyse bereit: http://127.0.0.1:{server.server_port}/health", flush=True)
        elif options.source == "mac-camera":
            print(f"Direkte Mac-Kamera {options.camera_index}: kein Browser und keine Ports erforderlich.", flush=True)
        else:
            print(f"Direkter Jetson-Empfang: {options.signaling_url}; Empfaenger-ID {options.receiver_id}. Kein Browser erforderlich.", flush=True)
        print(f"Diagnoselog: {diagnostics.path}", flush=True)
        print("Im Analysefenster Erkennung einstellen." if not server else "Im Mac-Browser 'Analyse einschalten'; im Analysefenster Erkennung einstellen.", flush=True)
        if options.benchmark:
            from live_benchmark import run_benchmark
            run_benchmark(app, widget, server)
            return 0
        if options.self_test:
            if options.source == "mac-camera":
                from native_camera_self_test import run_test
                run_test(app, widget)
            elif options.source == "jetson-webrtc":
                from direct_webrtc_self_test import run_test
                print(json.dumps(run_test(app, widget), indent=2), flush=True)
            else:
                self_test(app, widget, server, options.self_test_source)
            return 0
        if options.source == "mac-camera":
            from native_camera import NativeCamera
            widget.attach_camera(NativeCamera(store, index=options.camera_index))
        elif options.source == "jetson-webrtc":
            from direct_webrtc import DirectWebRTCReceiver
            widget.attach_camera(DirectWebRTCReceiver(store, options.signaling_url, options.receiver_id, options.sender_id))
        signal.signal(signal.SIGINT, lambda *_: QTimer.singleShot(0, widget.close))
        heartbeat = QTimer()
        heartbeat.timeout.connect(lambda: None)
        heartbeat.start(200)
        return app.exec()
    finally:
        if widget:
            widget.shutdown()
        if server:
            server.shutdown()
            server.server_close()


def self_test(app, widget, server, source_kind="live_browser_webrtc"):
    import cv2
    import numpy as np
    from run_demo import write_csv
    local_camera = source_kind == "browser_local_camera"
    output = BASE / ("test_results/mac_camera" if local_camera else "test_results/live_analysis")
    output.mkdir(parents=True, exist_ok=True)
    endpoint = f"http://127.0.0.1:{server.server_port}/frame"
    for index in range(30):
        frame = np.full((480, 640, 3), 22, np.uint8)
        cv2.rectangle(frame, (150+index*3, 200), (190+index*3, 222), (245, 245, 245), -1)
        ok, jpeg = cv2.imencode(".jpg", frame)
        if not ok:
            raise RuntimeError("Synthetisches JPEG konnte nicht erstellt werden.")
        data = dict(source_kind=source_kind, stream_id="synthetic-http-demo", frame_index=index, media_time_seconds=index*.2,
                    presented_frames=index*6, encode_age_ms=0., jpeg=base64.b64encode(jpeg).decode())
        request = urllib.request.Request(endpoint, json.dumps(data).encode(),
            headers={"Origin": "http://127.0.0.1:8081", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=3) as response:
            if response.status != 202:
                raise RuntimeError("HTTP-Bruecke hat das Testbild abgewiesen.")
        app.processEvents()
        widget.poll_frames()
    records = widget.classic_frame_records
    if len(records) != 30 or len(widget.classic_measurements) != 28:
        raise RuntimeError("Synthetische HTTP-Analyse hat unerwartete Frame-/Messpunktzahlen.")
    if any(row["source_kind"] != source_kind for row in records + widget.classic_measurements):
        raise RuntimeError("Die Bildquelle ist im Export falsch gekennzeichnet.")
    widget.update_map_view(force=True)
    widget.refresh_metrics(time.monotonic())
    widget.grab().save(str(output / "live_gui.png"))
    write_csv(output / "frames.csv", records)
    write_csv(output / "measurements.csv", widget.classic_measurements)
    report = dict(schema_version=1, source_kind=source_kind, stream_id="synthetic-http-demo", enabled=True, phase="waiting",
        visibility="visible", video_paused=False, webrtc_state="unknown" if local_camera else "connected", sent=30, errors=1,
        decoded_frames=180, webrtc_frames_decoded=None if local_camera else 180,
        last_error="Synthetischer Test: HTTP-Antwort hat das Zeitlimit ueberschritten")
    request = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/diagnostics",
        json.dumps(report).encode(), headers={"Origin": "http://127.0.0.1:8081", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=3) as response:
        if response.status != 202:
            raise RuntimeError("Synthetische Browserdiagnose wurde nicht angenommen.")
    widget.last_received = time.monotonic()-2
    widget.poll_frames()
    if not widget.stream_stale or widget.trajectory_points[-1] is not None:
        raise RuntimeError("Bei Streamausfall bleibt ein aktueller Messpunkt stehen.")
    widget.grab().save(str(output / "stream_missing.png"))
    widget.refresh_metrics(time.monotonic())
    widget.live_tabs.setCurrentIndex(2)
    app.processEvents()
    widget.drain_diagnostics()
    widget.logs_text.scrollToBottom()
    app.processEvents()
    widget.grab().save(str(output / "diagnostics_gui.png"))
    events = widget.store.diagnostics.since(0)
    (output / "diagnostic_events.jsonl").write_text("".join(json.dumps(event, ensure_ascii=False)+"\n" for event in events))
    if not any(event["code"] == "FRAME_GAP" and "Synthetischer Test" in event["message"] for event in events):
        raise RuntimeError("Browserfehler wurde beim Bildausfall nicht im Diagnoseprotokoll sichtbar.")
    summary = dict(input="synthetic JPEGs over actual loopback HTTP", source_kind=source_kind, frames=30, measurements=28,
        clock="synthetic browser media time, 0.2-second steps; not real capture timing",
        stream_gap_removes_current_point=True, browser_diagnostics_received=True, received=widget.store.status(),
        limitations="No real browser, Mac camera or Jetson in this test; no real accuracy or latency claim.")
    (output / "summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        raise SystemExit(f"Liveanalyse konnte nicht starten: {exc}")
