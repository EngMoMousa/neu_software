"""Download verified real footage and run the actual sandbox pipeline.

python run_demo.py                 # evaluate the sailboat, without a display
python run_demo.py --clip 1911     # difficult counterexample
python run_demo.py --gui           # interactive sandbox with the tested profile
python run_demo.py --gui-check     # worker, signals and rendering through video end
"""

import argparse
from collections import Counter
from dataclasses import asdict
import csv
import hashlib
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from reference_evaluation import file_digest, pipeline_digest
from classic_settings import settings_from_args

BASE_DIR = Path(__file__).resolve().parent


def get_video(clip):
    sources = json.loads((BASE_DIR / "testdata/sources.json").read_text())
    source = sources[clip]
    target = BASE_DIR / "testdata" / f"mixkit_{clip}.mp4"
    if not target.exists():
        temporary = target.with_suffix(".download")
        try:
            with urllib.request.urlopen(source["download"], timeout=60) as response:
                with temporary.open("wb") as output:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        output.write(chunk)
            digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
            if digest != source["sha256"]:
                raise ValueError("Download-Pruefsumme stimmt nicht mit dem dokumentierten Video ueberein.")
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    if hashlib.sha256(target.read_bytes()).hexdigest() != source["sha256"]:
        raise ValueError(f"Videodatei hat eine unerwartete Pruefsumme: {target}")
    return target, source


def write_csv(path, rows):
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    if rows:
        with path.open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sources = json.loads((BASE_DIR / "testdata/sources.json").read_text())
    parser.add_argument("--clip", choices=sorted(sources), default="50185")
    parser.add_argument("--gui", action="store_true")
    parser.add_argument("--gui-check", action="store_true")
    parser.add_argument("--baseline", action="store_true", help="Vergleich ohne zeitliche Zuordnung")
    parser.add_argument("--profile", default="", help="Optionales alternatives JSON-Profil")
    parser.add_argument("--output-dir", default="", help="Separater Ergebnisordner fuer reproduzierbare Vergleiche")
    options = parser.parse_args()
    if options.baseline and (options.gui or options.gui_check):
        parser.error("--baseline ist nur fuer die Offline-Auswertung verfuegbar")
    if not options.gui:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    import cv2
    import numpy as np
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    import video_file_receiver as sandbox

    video, source = get_video(options.clip)
    profile = Path(options.profile).expanduser().resolve() if options.profile else BASE_DIR / "profiles" / source.get("default_profile", f"mixkit_{options.clip}.json")
    saved_argv = sys.argv
    sys.argv = [saved_argv[0], "--video-file", str(video), "--classic-profile", str(profile), "--classic", "--no-yolo", "--no-loop",
                "--display-width", "640", "--display-height", "360", "--frame-skip", "1", "--map-smoothing", "9"]
    try:
        args = sandbox.parse_args()
    finally:
        sys.argv = saved_argv
    app = QApplication.instance() or QApplication([])
    widget = sandbox.VideoSandboxWidget(args)
    app.aboutToQuit.connect(widget.shutdown)
    output_dir = BASE_DIR / "test_results" / f"mixkit_{options.clip}" / ("baseline" if options.baseline else "tracking")
    if options.output_dir:
        output_dir = Path(options.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    if options.gui or options.gui_check:
        widget.show()
        QTimer.singleShot(0, widget.start_video)
        if options.gui_check:
            metadata = cv2.VideoCapture(str(video))
            source_frames = int(metadata.get(cv2.CAP_PROP_FRAME_COUNT))
            metadata.release()
            expected_indices = list(range(0, source_frames, max(1, args.frame_skip)))
            state = {"started": False}
            deadline = time.monotonic() + 60

            def check_finished():
                state["started"] |= widget.thread is not None
                if state["started"] and widget.thread is None:
                    complete = bool(expected_indices) and [row["frame_index"] for row in widget.classic_frame_records] == expected_indices
                    widget.grab().save(str(output_dir / "gui.png"))
                    result = {"measurements": len(widget.classic_measurements), "finished": complete,
                              "frames": len(widget.classic_frame_records),
                              "first_frame": widget.classic_frame_records[0] if widget.classic_frame_records else None,
                              "last_frame": widget.classic_frame_records[-1] if widget.classic_frame_records else None,
                              "tracking_states": dict(Counter(row["track_status"] for row in widget.classic_frame_records)),
                              "logs": widget.log_lines}
                    (output_dir / "gui_check.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
                    widget.close()
                    if not complete:
                        app.exit(1)
                elif time.monotonic() > deadline:
                    widget.add_log("GUI-Test: Zeitlimit ueberschritten.")
                    app.exit(1)

            timer = QTimer()
            timer.timeout.connect(check_finished)
            timer.start(100)
        return app.exec()

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f"Video konnte nicht geoeffnet werden: {video}")
    fps = cap.get(cv2.CAP_PROP_FPS)
    expected_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    source_size = [int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))]
    writer = cv2.VideoWriter(str(output_dir / "annotated.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps, (640, 540))
    if not writer.isOpened():
        cap.release()
        raise RuntimeError("Ausgabevideo konnte nicht erstellt werden.")
    frame_rows, timings, sample_images = [], [], []
    sample_indices = set(np.linspace(0, expected_frames - 1, 12, dtype=int).tolist())
    index = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            canvas = sandbox.fit_frame_to_canvas(frame, 640, 360)
            started = time.perf_counter()
            if options.baseline:
                overlay, diagnostics = widget.classic_processor.process(canvas, "overlay")
                diagnostics.update(frame_index=index, video_time_seconds=index / fps)
                widget.record_classic_measurement(diagnostics)
            else:
                overlay, diagnostics = widget.process_classic_frame(canvas, "overlay", index, index / fps)
            timings.append((time.perf_counter() - started) * 1000)
            candidate = diagnostics["candidate"]
            frame_rows.append(dict(widget.classic_frame_records[-1],
                                   raw_detected=int(diagnostics["candidate_count"] > 0),
                                   detected=int(candidate is not None)))
            if candidate:
                widget.classic_measurements[-1].update(frame_index=index, video_time_seconds=index / fps)
            if index in sample_indices:
                sample = overlay.copy()
                cv2.putText(sample, f"Frame {index} / t={index/fps:.2f}s", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, .65, (255, 255, 255), 2)
                sample_images.append(sample)
            writer.write(np.vstack((overlay, widget.build_map_frame(640, 180))))
            index += 1
    finally:
        cap.release()
        writer.release()
    write_csv(output_dir / "measurements.csv", widget.classic_measurements)
    write_csv(output_dir / "frames.csv", frame_rows)
    cv2.imwrite(str(output_dir / "map.png"), widget.build_map_frame(960, 540))
    if len(sample_images) == 12:
        contact = np.vstack([np.hstack(sample_images[i:i+3]) for i in range(0, 12, 3)])
        cv2.imwrite(str(output_dir / "contact_sheet.jpg"), contact)
    summary = {
        "source": source, "profile": json.loads(profile.read_text()),
        "effective_classic_parameters": settings_from_args(args),
        "provenance": {"video_sha256": source["sha256"], "profile_sha256": file_digest(profile),
                       "pipeline_sha256": pipeline_digest(BASE_DIR)},
        "artifacts": {name: file_digest(output_dir / name) for name in ("measurements.csv", "frames.csv", "annotated.mp4")},
        "source_size": source_size, "canvas_size": [640, 360], "fps": fps,
        "frames_expected": expected_frames, "frames_decoded": index,
        "duration_seconds": index / fps,
        "frames_with_candidate": len(widget.classic_measurements),
        "frames_with_raw_candidates": sum(row["candidate_count"] > 0 for row in frame_rows),
        "frames_with_measurement": len(widget.classic_measurements),
        "association_mode": "largest_candidate" if options.baseline else "temporal_tracking",
        "tracking_config": asdict(widget.classic_tracker.config),
        "tracking_states": dict(Counter(row["track_status"] for row in frame_rows)),
        "detection_coverage_percent": 100 * len(widget.classic_measurements) / index if index else 0,
        "raw_detection_coverage_percent": 100 * sum(row["candidate_count"] > 0 for row in frame_rows) / index if index else 0,
        "measurement_coverage_percent": 100 * len(widget.classic_measurements) / index if index else 0,
        "candidate_count_max": max((r["candidate_count"] for r in frame_rows), default=0),
        "pipeline_ms_median": float(np.median(timings)),
        "pipeline_ms_p95": float(np.percentile(timings, 95)),
        "timing_scope": "processing, association and record creation; excludes decode, map, GUI rendering and video encoding",
        "units": "pixels; image-relative, no camera-motion compensation or metric calibration",
        "validation_limit": "coverage is not detection accuracy; twelve snapshots available for visual review"
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    widget.close()
    print(json.dumps(summary, indent=2))
    print(f"Ergebnisse: {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
