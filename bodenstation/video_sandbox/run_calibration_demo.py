"""Synthetic, known-geometry end-to-end test. Never calibrates Internet footage.

python run_calibration_demo.py              # generate, process, export and verify
python run_calibration_demo.py --gui-check  # actual Qt worker through video end
python run_calibration_demo.py --gui        # interactive, clearly labelled demo
"""

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path
from reference_evaluation import file_digest, pipeline_digest

BASE_DIR = Path(__file__).resolve().parent


def create_fixture(directory):
    import cv2
    import numpy as np
    from planar_calibration import PlanarCalibration, video_digest

    directory.mkdir(parents=True, exist_ok=True)
    video = directory / "synthetic_plane.mp4"
    if video.exists() and (directory / "calibration.json").exists() and (directory / "ground_truth.json").exists():
        calibration = PlanarCalibration.load(directory / "calibration.json")
        calibration.validate_context(video_digest(video), [640, 360])
        if calibration.unit != "synthetic_m":
            raise ValueError("Die Demo benoetigt ausdruecklich synthetische Referenzen.")
        return video, calibration, json.loads((directory / "ground_truth.json").read_text())
    # Independent scene generator: world (m) -> rendered image, perspective skew.
    ground = np.array([[0, 0], [20, 0], [20, 12], [0, 12]], dtype=np.float32)
    image = np.array([[55, 325], [590, 300], [560, 40], [80, 65]], dtype=np.float32)
    camera = cv2.getPerspectiveTransform(ground, image)

    def project(points):
        return cv2.perspectiveTransform(np.asarray(points, dtype=np.float64).reshape(-1, 1, 2), camera)[:, 0]

    background = np.full((360, 640, 3), 30, dtype=np.uint8)
    polygon = image.astype(np.int32).reshape(-1, 1, 2)
    cv2.fillConvexPoly(background, polygon, (45, 65, 40))
    for x in range(0, 21, 2):
        line = project([[x, 0], [x, 12]]).round().astype(int)
        cv2.line(background, tuple(line[0]), tuple(line[1]), (65, 95, 65), 1)
    for y in range(0, 13, 2):
        line = project([[0, y], [20, y]]).round().astype(int)
        cv2.line(background, tuple(line[0]), tuple(line[1]), (65, 95, 65), 1)
    cv2.putText(background, "SYNTHETISCHE DEMO - bekannte Geometrie", (15, 22), cv2.FONT_HERSHEY_SIMPLEX, .55, (110, 110, 110), 1)
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 24, (640, 360))
    if not writer.isOpened():
        raise RuntimeError("Synthetisches Video konnte nicht erzeugt werden.")
    truth = []
    try:
        for index in range(120):
            x = 3 + 14*index/119
            y = 5 + 2*np.sin(np.pi*index/119)
            pixel = project([[x, y]])[0]
            px, py = np.rint(pixel).astype(int)
            frame = background.copy()
            # Bounding-box bottom centre is exactly the integer rendered anchor.
            cv2.rectangle(frame, (px-6, py-15), (px+5, py-1), (255, 255, 255), -1)
            writer.write(frame)
            truth.append({"frame_index": index, "video_time_seconds": index/24,
                          "ground_x_m": float(x), "ground_y_m": float(y),
                          "image_anchor_x": float(pixel[0]), "image_anchor_y": float(pixel[1])})
    finally:
        writer.release()
    controls_ground = np.array([[7, 8], [14, 4], [5, 3]], dtype=float)
    payload = {"schema_version": 1, "camera_fixed": True, "reference_kind": "synthetic",
               "canvas_size": [640, 360], "video_sha256": video_digest(video), "reference_frame_index": 0,
               "max_error_m": .01, "reference_points": np.column_stack((image, ground)).tolist(),
               "control_points": np.column_stack((project(controls_ground), controls_ground)).tolist()}
    calibration = PlanarCalibration(payload)
    calibration.save(directory / "calibration.json")
    (directory / "ground_truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    return video, calibration, truth


def write_csv(path, rows):
    if rows:
        with path.open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gui-check", action="store_true")
    parser.add_argument("--gui", action="store_true")
    options = parser.parse_args()
    if not options.gui:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import cv2
    import numpy as np
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QImage, QPixmap
    from PySide6.QtWidgets import QApplication
    from calibration_dialog import CalibrationDialog
    import video_file_receiver as sandbox

    directory = BASE_DIR / "test_results" / "planar_calibration"
    video, calibration, truth = create_fixture(directory)
    write_csv(directory / "ground_truth.csv", truth)
    from classic_settings import SETTING_FIELDS
    parameters = {name: default for name, _, _, _, default in SETTING_FIELDS}
    parameters.update(classic_roi_left=0., classic_roi_right=100.)
    profile = directory / "profile.json"
    profile.write_text(json.dumps({"schema_version": 1, "parameters": parameters}, indent=2), encoding="utf-8")
    saved = sys.argv
    sys.argv = [saved[0], "--video-file", str(video), "--calibration", str(directory / "calibration.json"),
                "--classic-profile", str(profile), "--frame-skip", "1", "--display-width", "640", "--display-height", "360",
                "--no-yolo", "--classic", "--no-loop"]
    try:
        args = sandbox.parse_args()
    finally:
        sys.argv = saved
    app = QApplication.instance() or QApplication([])
    widget = sandbox.VideoSandboxWidget(args)
    app.aboutToQuit.connect(widget.shutdown)
    if options.gui or options.gui_check:
        widget.show()
        QTimer.singleShot(0, widget.start_video)
        if options.gui_check:
            state = {"started": False}
            deadline = time.monotonic()+30
            def finish_check():
                state["started"] |= widget.thread is not None
                if state["started"] and widget.thread is None:
                    records = widget.classic_frame_records
                    valid = ([row["frame_index"] for row in records] == list(range(120))
                             and len(widget.classic_measurements) == 118
                             and all(row["ground_unit"] == "synthetic_m" for row in records)
                             and all(row["ground_x_m"] is not None for row in widget.classic_measurements))
                    widget.grab().save(str(directory / "gui_worker.png"))
                    (directory / "gui_check.json").write_text(json.dumps({"finished": valid,
                        "frames": len(records), "measurements": len(widget.classic_measurements),
                        "calibration_id": widget.calibration.calibration_id}, indent=2), encoding="utf-8")
                    widget.close()
                    if not valid:
                        app.exit(1)
                elif time.monotonic() > deadline:
                    app.exit(1)
            timer = QTimer()
            timer.timeout.connect(finish_check)
            timer.start(100)
        return app.exec()

    capture = cv2.VideoCapture(str(video))
    writer = cv2.VideoWriter(str(directory / "annotated.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 24, (640, 540))
    if not capture.isOpened() or not writer.isOpened():
        raise RuntimeError("Demo-Eingabe oder Ausgabe konnte nicht geoeffnet werden.")
    index = 0
    first_frame = None
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if first_frame is None:
                first_frame = frame.copy()
            output, _ = widget.process_classic_frame(frame, "overlay", index, index/24)
            writer.write(np.vstack((output, widget.build_map_frame(640, 180))))
            index += 1
    finally:
        capture.release()
        writer.release()
    rows = widget.classic_measurements
    errors = []
    for row in rows:
        expected = truth[row["frame_index"]]
        error = np.hypot(row["ground_x_m"]-expected["ground_x_m"], row["ground_y_m"]-expected["ground_y_m"])
        errors.append(float(error))
        row["synthetic_ground_truth_error_m"] = float(error)
    if index != 120 or len(rows) != 118 or max(errors, default=1) > .15:
        raise AssertionError(f"Synthetischer End-to-End-Test fehlgeschlagen: Frames={index}, Messungen={len(rows)}")
    write_csv(directory / "measurements.csv", rows)
    widget.save_calibration_sidecar(directory / "measurements.csv")
    write_csv(directory / "frames.csv", widget.classic_frame_records)
    cv2.imwrite(str(directory / "map.png"), widget.build_map_frame(960, 540))
    rgb = cv2.cvtColor(output, cv2.COLOR_BGR2RGB)
    display_image = QImage(rgb.data, 640, 360, rgb.strides[0], QImage.Format_RGB888).copy()
    widget.pixmap_item.setPixmap(QPixmap.fromImage(display_image))
    widget.update_map_view()
    widget.show()
    app.processEvents()
    widget.grab().save(str(directory / "gui_offline.png"))
    dialog = CalibrationDialog(first_frame, calibration.data["video_sha256"], 0, calibration)
    dialog.show()
    app.processEvents()
    dialog.grab().save(str(directory / "calibration_dialog.png"))
    assert dialog.calibration.calibration_id == calibration.calibration_id
    dialog.close()
    summary = {"reference_kind": "synthetic", "frames": index, "measurements": len(rows),
               "provenance": {"video_sha256": file_digest(video),
                              "calibration_sha256": file_digest(directory / "calibration.json"),
                              "pipeline_sha256": pipeline_digest(BASE_DIR), "generator_sha256": file_digest(__file__)},
               "artifacts": {name: file_digest(directory / name) for name in ("measurements.csv", "frames.csv", "annotated.mp4", "ground_truth.csv")},
               "unit": "synthetic_m", "plane_size_m": [20, 12],
               "trajectory_error_rms_m": float(np.sqrt(np.mean(np.square(errors)))),
               "trajectory_error_max_m": max(errors),
               "control_error_max_m": float(calibration.control_errors.max()),
               "calibration_id": calibration.calibration_id,
               "limitation": "Known synthetic camera and plane only; not real-world measurement accuracy."}
    (directory / "summary.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf-8")
    widget.close()
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
