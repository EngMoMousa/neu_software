r"""Erzeugt die Bilder und Kennzahlen fuer die Kartierungs-Dokumentation.

Das Skript benutzt bewusst denselben Code wie die Sandbox
(video_sandbox/video_file_receiver.py). Dadurch zeigen die Doku-Bilder
exakt das, was in der GUI zu sehen ist, und nicht eine Nachbildung.

Aufruf:
    ..\empfaenger\.venv\Scripts\python.exe make_doku_bilder.py
"""

import json
import os
import statistics
import sys
from pathlib import Path

DOKU_DIR = Path(__file__).resolve().parent
BODENSTATION_DIR = DOKU_DIR.parent
SANDBOX_DIR = BODENSTATION_DIR / "video_sandbox"
BILDER_DIR = DOKU_DIR / "bilder"

# Gleiche Standardwerte wie start_video_sandbox.ps1, damit die Doku den
# tatsaechlich benutzten Arbeitsstand beschreibt.
DEFAULT_ENV = {
    "VIDEO_FILE": str(SANDBOX_DIR / "prepared_174759-852025163.mp4"),
    "DISABLE_YOLO": "1",
    "CLASSIC_MODE": "1",
    "CLASSIC_VIEW": "overlay",
    "CLASSIC_LABEL": "boat",
    "CLASSIC_ROI_LEFT": "47",
    "CLASSIC_ROI_RIGHT": "72",
    "MAP_SMOOTHING_WINDOW": "9",
}
for key, value in DEFAULT_ENV.items():
    os.environ.setdefault(key, value)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, str(SANDBOX_DIR))

import cv2  # noqa: E402
import numpy  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import video_file_receiver as vfr  # noqa: E402

VIEWS = ["overlay", "gray", "blur", "mask", "morph", "edges", "contours"]
MAP_WIDTH = 760
MAP_HEIGHT = 420


def build_args():
    argv_backup = sys.argv
    sys.argv = [argv_backup[0]]
    try:
        return vfr.parse_args()
    finally:
        sys.argv = argv_backup


def open_video(args):
    video_path = Path(args.video_file).expanduser().resolve()
    if not video_path.exists():
        raise SystemExit(f"Videodatei nicht gefunden: {video_path}")
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise SystemExit(f"OpenCV konnte das Video nicht oeffnen: {video_path}")
    return cap, video_path


def collect_track(widget, args, cap):
    """Laeuft einmal komplett durch das Video und sammelt alle Messpunkte."""
    stats = {
        "frames": 0,
        "frames_mit_treffer": 0,
        "flaechen": [],
        "kandidaten_pro_frame": [],
    }
    hero = {"score": -1.0, "frame": None, "index": -1}

    while True:
        ok, frame = cap.read()
        if not ok:
            break

        canvas = numpy.ascontiguousarray(
            vfr.fit_frame_to_canvas(frame, args.display_width, args.display_height)
        )
        _, diagnostics = widget.classic_processor.process(canvas.copy(), "overlay")
        widget.record_classic_measurement(diagnostics)

        stats["frames"] += 1
        stats["kandidaten_pro_frame"].append(diagnostics["candidate_count"])
        candidate = diagnostics.get("candidate")
        if candidate is not None:
            stats["frames_mit_treffer"] += 1
            stats["flaechen"].append(candidate["area"])
            # Bestes Doku-Frame: grosse Flaeche und moeglichst wenig Stoerkandidaten.
            score = candidate["area"] - 60.0 * (diagnostics["candidate_count"] - 1)
            if score > hero["score"]:
                hero = {"score": score, "frame": canvas.copy(), "index": stats["frames"] - 1}

    return stats, hero


def save_stage_images(widget, hero_frame):
    written = []
    for view in VIEWS:
        output, _ = widget.classic_processor.process(hero_frame.copy(), view)
        target = BILDER_DIR / f"stufe_{view}.png"
        cv2.imwrite(str(target), output)
        written.append(target.name)
    return written


MONTAGE_STAGES = [
    ("gray", "1 Grau"),
    ("blur", "2 Gauss"),
    ("mask", "3 Maske"),
    ("morph", "4 Morphologie"),
    ("contours", "5 Konturen"),
]


def crop_roi(image, roi, pad=0):
    x1, y1, x2, y2 = roi
    height, width = image.shape[:2]
    x1 = max(0, x1 - pad)
    y1 = max(0, y1 - pad)
    x2 = min(width, x2 + pad)
    y2 = min(height, y2 + pad)
    return image[y1:y2, x1:x2].copy()


def stage_image(widget, frame, view):
    """Reine Stufenansicht ohne ROI-Rahmen und ohne Achsen-Overlay."""
    images = widget.classic_processor.build_pipeline_images(frame)
    if view == "contours":
        output = frame.copy()
        candidates = widget.classic_processor.find_candidates(images["morph"])
        cv2.drawContours(
            output,
            [candidate["contour"] for candidate in candidates],
            -1,
            (255, 0, 255),
            1,
        )
        return output, images["roi"]
    if view in ("gray", "blur", "mask", "morph", "edges"):
        return cv2.cvtColor(images[view], cv2.COLOR_GRAY2BGR), images["roi"]
    return frame.copy(), images["roi"]


def save_roi_montage(widget, hero_frame):
    """ROI-Ausschnitt aller Stufen nebeneinander - die Kernabbildung der Doku."""
    label_height = 26
    tiles = []
    for view, caption in MONTAGE_STAGES:
        output, roi = stage_image(widget, hero_frame, view)
        tile = crop_roi(output, roi)
        banner = numpy.full((label_height, tile.shape[1], 3), (245, 245, 245), dtype=numpy.uint8)
        cv2.putText(banner, caption, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (30, 30, 30), 1, cv2.LINE_AA)
        tiles.append(numpy.vstack([banner, tile]))

    gap = numpy.full((tiles[0].shape[0], 6, 3), (245, 245, 245), dtype=numpy.uint8)
    montage = tiles[0]
    for tile in tiles[1:]:
        montage = numpy.hstack([montage, gap, tile])

    target = BILDER_DIR / "roi_vergleich.png"
    cv2.imwrite(str(target), montage)
    return target.name


def save_zoom(widget, hero_frame):
    """Starke Vergroesserung um den Messpunkt: Original neben Binaermaske."""
    images = widget.classic_processor.build_pipeline_images(hero_frame)
    candidates = widget.classic_processor.find_candidates(images["morph"])
    if not candidates:
        return None
    x, y, width, height = candidates[0]["bbox"]
    cx, cy = candidates[0]["center"]
    half = 46
    frame_height, frame_width = hero_frame.shape[:2]
    x1 = max(0, min(frame_width - 2 * half, cx - half))
    y1 = max(0, min(frame_height - 2 * half, cy - half))
    box = (x1, y1, x1 + 2 * half, y1 + 2 * half)

    original = crop_roi(hero_frame, box)
    morph = crop_roi(cv2.cvtColor(images["morph"], cv2.COLOR_GRAY2BGR), box)

    scale = 4
    original = cv2.resize(original, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    morph = cv2.resize(morph, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)

    mx, my = candidates[0]["measurement_point"]
    for image in (original, morph):
        cv2.rectangle(
            image,
            ((x - x1) * scale, (y - y1) * scale),
            ((x + width - x1) * scale, (y + height - y1) * scale),
            (0, 200, 255),
            2,
        )
        cv2.circle(image, ((mx - x1) * scale, (my - y1) * scale), 6, (255, 255, 0), -1, cv2.LINE_AA)

    gap = numpy.full((original.shape[0], 8, 3), (245, 245, 245), dtype=numpy.uint8)
    target = BILDER_DIR / "zoom_messpunkt.png"
    cv2.imwrite(str(target), numpy.hstack([original, gap, morph]))
    return target.name


def save_map_image(widget):
    map_frame = widget.build_map_frame(MAP_WIDTH, MAP_HEIGHT)
    target = BILDER_DIR / "karte_gesamt.png"
    cv2.imwrite(str(target), map_frame)
    return target.name


def save_measurements_csv(widget):
    import csv

    target = DOKU_DIR / "messpunkte_doku.csv"
    rows = widget.classic_measurements
    if not rows:
        return None
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return target.name


def main():
    BILDER_DIR.mkdir(parents=True, exist_ok=True)
    args = build_args()

    app = QApplication.instance() or QApplication([])
    widget = vfr.VideoSandboxWidget(args)

    cap, video_path = open_video(args)
    quelle = {
        "datei": video_path.name,
        "breite": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        "hoehe": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        "fps": round(float(cap.get(cv2.CAP_PROP_FPS)), 2),
        "frames_laut_header": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
    }

    stats, hero = collect_track(widget, args, cap)
    cap.release()

    if hero["frame"] is None:
        raise SystemExit("Kein Frame mit Detektion gefunden - Parameter pruefen.")

    bilder = save_stage_images(widget, hero["frame"])
    bilder.append(save_roi_montage(widget, hero["frame"]))
    zoom_name = save_zoom(widget, hero["frame"])
    if zoom_name:
        bilder.append(zoom_name)
    bilder.append(save_map_image(widget))
    csv_name = save_measurements_csv(widget)

    roi = widget.classic_processor.roi_rect(args.display_width, args.display_height)
    xs = [row["roi_measurement_x"] for row in widget.classic_measurements]
    ys = [row["roi_measurement_y"] for row in widget.classic_measurements]

    report = {
        "quelle": quelle,
        "canvas": [args.display_width, args.display_height],
        "roi_pixel": {"x1": roi[0], "y1": roi[1], "x2": roi[2], "y2": roi[3],
                      "breite": roi[2] - roi[0], "hoehe": roi[3] - roi[1]},
        "parameter": {
            "roi_links_prozent": args.classic_roi_left,
            "roi_rechts_prozent": args.classic_roi_right,
            "helligkeit_min": args.classic_bright_min,
            "saettigung_max": args.classic_saturation_max,
            "flaeche_min": args.classic_min_area,
            "flaeche_max": args.classic_max_area,
            "glaettung_fenster": args.map_smoothing,
        },
        "ergebnis": {
            "frames_gesamt": stats["frames"],
            "frames_mit_treffer": stats["frames_mit_treffer"],
            "trefferquote_prozent": round(
                100.0 * stats["frames_mit_treffer"] / max(1, stats["frames"]), 1
            ),
            "messpunkte": len(widget.classic_measurements),
            "flaeche_min": round(min(stats["flaechen"]), 1) if stats["flaechen"] else None,
            "flaeche_median": round(statistics.median(stats["flaechen"]), 1) if stats["flaechen"] else None,
            "flaeche_max": round(max(stats["flaechen"]), 1) if stats["flaechen"] else None,
            "kandidaten_median": statistics.median(stats["kandidaten_pro_frame"]) if stats["kandidaten_pro_frame"] else None,
            "kandidaten_max": max(stats["kandidaten_pro_frame"]) if stats["kandidaten_pro_frame"] else None,
            "roi_x_min": min(xs) if xs else None,
            "roi_x_max": max(xs) if xs else None,
            "roi_y_min": min(ys) if ys else None,
            "roi_y_max": max(ys) if ys else None,
        },
        "doku_frame_index": hero["index"],
        "dateien": bilder + ([csv_name] if csv_name else []),
    }

    report_path = DOKU_DIR / "doku_kennzahlen.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))

    widget.close()
    app.quit()


if __name__ == "__main__":
    main()
