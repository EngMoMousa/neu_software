import argparse
import concurrent.futures
import csv
import json
import os
import signal
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from classic_settings import SETTING_FIELDS, settings_from_args, validate_settings
from classic_tracking import ClassicTargetTracker
from hull_refinement import refine_hull
from planar_calibration import PlanarCalibration, video_digest
from planar_map import render_ground_map
from calibration_dialog import CalibrationDialog
from reference_dialog import ReferenceDialog

import cv2
import numpy
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QFont, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QRubberBand,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

YOLO = None
YOLO_IMPORT_ERROR = None


def get_yolo_class():
    global YOLO, YOLO_IMPORT_ERROR
    if YOLO is not None or YOLO_IMPORT_ERROR is not None:
        return YOLO

    try:
        from ultralytics import YOLO as yolo_class
    except ModuleNotFoundError as exc:
        YOLO_IMPORT_ERROR = exc
        return None

    YOLO = yolo_class
    return YOLO


BASE_DIR = Path(__file__).resolve().parent
BODENSTATION_DIR = BASE_DIR.parent
EMPFAENGER_DIR = BODENSTATION_DIR / "empfaenger"

STATUS = ["Getrennt", "Verbunden", "Verbinden ...", "Fehler", "Pausiert"]
STATUS_COLOR = {
    STATUS[0]: "gray",
    STATUS[1]: "green",
    STATUS[2]: "orange",
    STATUS[3]: "red",
    STATUS[4]: "#1f5fbf",
}


CLASSIC_VIEW_OPTIONS = [
    ("Overlay", "overlay"),
    ("Grau", "gray"),
    ("Gauss", "blur"),
    ("Maske", "mask"),
    ("Morphologie", "morph"),
    ("Kanten", "edges"),
    ("Konturen", "contours"),
]


def env(name, default):
    return os.environ.get(name, default)


def env_bool(name, default):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def fit_frame_to_canvas(frame, canvas_width, canvas_height):
    src_height, src_width = frame.shape[:2]
    if src_width <= 0 or src_height <= 0:
        return numpy.zeros((canvas_height, canvas_width, 3), dtype=numpy.uint8)

    scale = min(canvas_width / src_width, canvas_height / src_height)
    target_width = max(1, int(src_width * scale))
    target_height = max(1, int(src_height * scale))

    resized = cv2.resize(
        frame,
        (target_width, target_height),
        interpolation=cv2.INTER_LINEAR,
    )
    canvas = numpy.zeros((canvas_height, canvas_width, 3), dtype=frame.dtype)
    x_offset = (canvas_width - target_width) // 2
    y_offset = (canvas_height - target_height) // 2
    canvas[y_offset : y_offset + target_height, x_offset : x_offset + target_width] = resized
    return canvas


def parse_args():
    parser = argparse.ArgumentParser(
        description="Lokaler Video-Sandbox-Empfaenger ohne GStreamer/WebRTC."
    )
    parser.add_argument("--video-file", default=env("VIDEO_FILE", ""))
    parser.add_argument("--calibration", default="", help="Kalibrierung fuer dieses Video und diesen Canvas")
    parser.add_argument("--classic-profile", default="", help="JSON-Parameterprofil fuer klassische Verarbeitung")
    parser.add_argument("--yolo-model", default=env("YOLO_MODEL", ""))
    parser.add_argument("--conf", type=float, default=float(env("YOLO_CONF", "0.25")))
    parser.add_argument("--yolo-imgsz", type=int, default=int(env("YOLO_IMGSZ", "640")))
    parser.add_argument("--detect-every", type=int, default=int(env("YOLO_EVERY_N_FRAMES", "5")))
    parser.add_argument("--no-yolo", dest="use_yolo", action="store_false", default=not env_bool("DISABLE_YOLO", True))
    parser.add_argument("--classes", default=env("YOLO_CLASSES", ""))
    parser.add_argument("--frame-skip", type=int, default=int(env("FRAME_SKIP", "1")))
    parser.add_argument("--detection-hold", type=float, default=float(env("DETECTION_HOLD_SECONDS", "0.7")))
    parser.add_argument("--manual-label", default=env("MANUAL_TARGET_LABEL", "boat"))
    parser.add_argument("--manual-track-every", type=int, default=int(env("MANUAL_TRACK_EVERY_N_FRAMES", "2")))
    parser.add_argument("--classic", dest="use_classic", action="store_true", default=env_bool("CLASSIC_MODE", True))
    parser.add_argument("--no-classic", dest="use_classic", action="store_false")
    parser.add_argument("--classic-view", default=env("CLASSIC_VIEW", "overlay"))
    parser.add_argument("--classic-label", default=env("CLASSIC_LABEL", "boat"))
    parser.add_argument("--classic-roi-left", type=float, default=float(env("CLASSIC_ROI_LEFT", "47")))
    parser.add_argument("--classic-roi-top", type=float, default=float(env("CLASSIC_ROI_TOP", "0")))
    parser.add_argument("--classic-roi-right", type=float, default=float(env("CLASSIC_ROI_RIGHT", "72")))
    parser.add_argument("--classic-roi-bottom", type=float, default=float(env("CLASSIC_ROI_BOTTOM", "100")))
    parser.add_argument("--classic-bright-min", type=int, default=int(env("CLASSIC_BRIGHT_MIN", "145")))
    parser.add_argument("--classic-saturation-max", type=int, default=int(env("CLASSIC_SATURATION_MAX", "95")))
    parser.add_argument("--classic-hue-min", type=int, default=int(env("CLASSIC_HUE_MIN", "0")))
    parser.add_argument("--classic-hue-max", type=int, default=int(env("CLASSIC_HUE_MAX", "179")))
    parser.add_argument("--classic-saturation-min", type=int, default=int(env("CLASSIC_SATURATION_MIN", "0")))
    parser.add_argument("--classic-max-aspect", type=float, default=float(env("CLASSIC_MAX_ASPECT", "3.2")))
    parser.add_argument("--classic-refine-hull", type=int, choices=[0, 1], default=0,
                        help="Experimentelle lokale Rumpfschaetzung um den Farbkandidaten")
    parser.add_argument("--classic-min-area", type=int, default=int(env("CLASSIC_MIN_AREA", "40")))
    parser.add_argument("--classic-max-area", type=int, default=int(env("CLASSIC_MAX_AREA", "3000")))
    parser.add_argument("--classic-log-interval", type=float, default=float(env("CLASSIC_LOG_INTERVAL", "1.5")))
    parser.add_argument("--map-smoothing", type=int, default=int(env("MAP_SMOOTHING_WINDOW", "9")))
    parser.add_argument("--loop", dest="loop", action="store_true", default=env_bool("LOOP_VIDEO", True))
    parser.add_argument("--no-loop", dest="loop", action="store_false")
    parser.add_argument("--display-width", type=int, default=int(env("DISPLAY_WIDTH", "640")))
    parser.add_argument("--display-height", type=int, default=int(env("DISPLAY_HEIGHT", "360")))
    args = parser.parse_args()
    if args.classic_profile:
        try:
            profile = json.loads(Path(args.classic_profile).read_text(encoding="utf-8"))
            if not isinstance(profile, dict) or profile.get("schema_version") != 1:
                raise ValueError("Unbekanntes Profilformat.")
            for name, value in validate_settings(profile.get("parameters")).items():
                setattr(args, name, value)
        except (OSError, ValueError) as exc:
            parser.error(f"Parameterprofil konnte nicht geladen werden: {exc}")
    try:
        validate_settings(settings_from_args(args))
    except ValueError as exc:
        parser.error(str(exc))
    args.calibration_model = None
    if args.calibration:
        try:
            args.calibration_model = PlanarCalibration.load(args.calibration)
            args.calibration_model.validate_context(video_digest(args.video_file), [args.display_width, args.display_height])
        except (OSError, ValueError) as exc:
            parser.error(f"Kalibrierung konnte nicht geladen werden: {exc}")
    return args


class TemplateTracker:
    def __init__(self, frame, bbox, min_score=0.12):
        x, y, width, height = [int(value) for value in bbox]
        self.bbox = (x, y, width, height)
        self.score = 1.0
        self.min_score = min_score
        self.search_margin = max(45, int(max(width, height) * 2.0))

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        self.template = gray[y : y + height, x : x + width].copy()
        if self.template.size == 0:
            raise ValueError("Leerer Tracking-Ausschnitt.")

        self.use_sqdiff = float(numpy.std(self.template)) < 1.0

    def update(self, frame):
        x, y, width, height = self.bbox
        frame_height, frame_width = frame.shape[:2]

        x0 = max(0, x - self.search_margin)
        y0 = max(0, y - self.search_margin)
        x1 = min(frame_width, x + width + self.search_margin)
        y1 = min(frame_height, y + height + self.search_margin)

        search = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        if search.shape[0] < height or search.shape[1] < width:
            return False, self.bbox, 0.0

        method = cv2.TM_SQDIFF_NORMED if self.use_sqdiff else cv2.TM_CCOEFF_NORMED
        result = cv2.matchTemplate(search, self.template, method)
        min_value, max_value, min_location, max_location = cv2.minMaxLoc(result)

        if self.use_sqdiff:
            score = 1.0 - float(min_value)
            best_location = min_location
        else:
            score = float(max_value)
            best_location = max_location

        if score < self.min_score:
            self.score = score
            return False, self.bbox, score

        new_x = x0 + best_location[0]
        new_y = y0 + best_location[1]
        self.bbox = (new_x, new_y, width, height)
        self.score = score
        return True, self.bbox, score


class ClassicBoatProcessor:
    def __init__(self, args):
        self.args = args
        self.label = args.classic_label

    def roi_rect(self, width, height):
        left = max(0.0, min(100.0, self.args.classic_roi_left))
        top = max(0.0, min(100.0, self.args.classic_roi_top))
        right = max(0.0, min(100.0, self.args.classic_roi_right))
        bottom = max(0.0, min(100.0, self.args.classic_roi_bottom))

        if right <= left:
            left, right = 0.0, 100.0
        if bottom <= top:
            top, bottom = 0.0, 100.0

        x1 = int(width * left / 100.0)
        y1 = int(height * top / 100.0)
        x2 = int(width * right / 100.0)
        y2 = int(height * bottom / 100.0)
        return x1, y1, max(x1 + 1, x2), max(y1 + 1, y2)

    def build_pipeline_images(self, frame):
        height, width = frame.shape[:2]
        roi = self.roi_rect(width, height)
        x1, y1, x2, y2 = roi

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        blur = cv2.GaussianBlur(gray, (5, 5), 0)
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

        bright_min = max(0, min(255, self.args.classic_bright_min))
        saturation_max = max(0, min(255, self.args.classic_saturation_max))
        bright_mask = cv2.inRange(blur, bright_min, 255)
        color_mask = cv2.inRange(hsv, (self.args.classic_hue_min, self.args.classic_saturation_min, bright_min),
                                (self.args.classic_hue_max, saturation_max, 255))
        mask = cv2.bitwise_and(bright_mask, color_mask)

        roi_mask = numpy.zeros((height, width), dtype=numpy.uint8)
        roi_mask[y1:y2, x1:x2] = 255
        mask = cv2.bitwise_and(mask, roi_mask)

        open_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        morph = cv2.morphologyEx(mask, cv2.MORPH_OPEN, open_kernel)
        morph = cv2.morphologyEx(morph, cv2.MORPH_CLOSE, close_kernel)
        edges = cv2.Canny(blur, 50, 150)
        edges = cv2.bitwise_and(edges, roi_mask)

        return {
            "gray": gray,
            "blur": blur,
            "mask": mask,
            "morph": morph,
            "edges": edges,
            "roi": roi,
        }

    def find_candidates(self, morph):
        contours, _ = cv2.findContours(morph, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        candidates = []
        min_area = max(1, self.args.classic_min_area)
        max_area = max(min_area, self.args.classic_max_area)

        for contour in contours:
            area = float(cv2.contourArea(contour))
            if area < min_area or area > max_area:
                continue

            x, y, width, height = cv2.boundingRect(contour)
            if width < 4 or height < 4:
                continue

            aspect = width / float(height)
            if aspect < 0.18 or aspect > self.args.classic_max_aspect:
                continue

            center = (x + width // 2, y + height // 2)
            measurement_point = (x + width // 2, y + height)
            candidates.append(
                {
                    "bbox": (x, y, width, height),
                    "area": area,
                    "aspect": aspect,
                    "center": center,
                    "measurement_point": measurement_point,
                    "contour": contour,
                }
            )

        candidates.sort(key=lambda candidate: candidate["area"], reverse=True)
        return candidates

    def draw_candidate(self, frame, candidate, color=(0, 200, 255), selected=True):
        x, y, width, height = candidate["bbox"]
        cx, cy = candidate["center"]
        mx, my = candidate["measurement_point"]
        thickness = 2 if selected else 1
        cv2.rectangle(frame, (x, y), (x + width, y + height), color, thickness)
        cv2.circle(frame, (cx, cy), 4, (0, 0, 255), -1)
        cv2.circle(frame, (mx, my), 4, (255, 255, 0), -1)
        if selected and "measurement_bbox" in candidate:
            hx, hy, hw, hh = candidate["measurement_bbox"]
            cv2.rectangle(frame, (hx, hy), (hx+hw, hy+hh), (220, 80, 220), 1)
            cv2.putText(frame, "Rumpf lokal: " + candidate["refinement_status"],
                        (10, frame.shape[0]-10), cv2.FONT_HERSHEY_SIMPLEX, .4, (220, 80, 220), 1)

        if selected:
            label = f"{self.label} {candidate['area']:.0f}"
            text_size, _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
            text_width, text_height = text_size
            cv2.rectangle(
                frame,
                (x, max(0, y - text_height - 6)),
                (x + text_width + 6, y),
                color,
                -1,
            )
            cv2.putText(
                frame,
                label,
                (x + 3, max(text_height + 1, y - 4)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (0, 0, 0),
                1,
                cv2.LINE_AA,
            )

    def annotate(self, frame, roi, candidates, selected):
        x1, y1, x2, y2 = roi
        cv2.rectangle(frame, (x1, y1), (x2, y2), (95, 95, 95), 1)
        origin = (max(0, x2 - 1), max(0, y2 - 1))
        cv2.circle(frame, origin, 4, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.arrowedLine(frame, origin, (max(x1, origin[0] - 42), origin[1]), (170, 170, 170), 1, cv2.LINE_AA, tipLength=0.25)
        cv2.arrowedLine(frame, origin, (origin[0], max(y1, origin[1] - 42)), (170, 170, 170), 1, cv2.LINE_AA, tipLength=0.25)
        cv2.putText(
            frame,
            "(0,0)",
            (max(x1, origin[0] - 47), max(14, origin[1] - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.35,
            (230, 230, 230),
            1,
            cv2.LINE_AA,
        )
        if selected is not None:
            measurement_point = selected["measurement_point"]
            cv2.line(frame, origin, measurement_point, (0, 190, 255), 2, cv2.LINE_AA)
        for candidate in candidates[:8]:
            if candidate is not selected:
                self.draw_candidate(frame, candidate, color=(80, 170, 80), selected=False)
        if selected is not None:
            self.draw_candidate(frame, selected, color=(0, 200, 255), selected=True)

    def process(self, frame, view_name, tracker=None, video_time=None):
        images = self.build_pipeline_images(frame)
        candidates = self.find_candidates(images["morph"])
        roi = images["roi"]
        selected = tracker.update(candidates, video_time) if tracker is not None else (candidates[0] if candidates else None)
        if selected is not None and self.args.classic_refine_hull:
            refined = refine_hull(frame, selected, roi)
            candidates = [refined if candidate is selected else candidate for candidate in candidates]
            selected = refined
        view_name = (view_name or "overlay").lower()

        if view_name == "gray":
            output = cv2.cvtColor(images["gray"], cv2.COLOR_GRAY2BGR)
        elif view_name == "blur":
            output = cv2.cvtColor(images["blur"], cv2.COLOR_GRAY2BGR)
        elif view_name == "mask":
            output = cv2.cvtColor(images["mask"], cv2.COLOR_GRAY2BGR)
        elif view_name == "morph":
            output = cv2.cvtColor(images["morph"], cv2.COLOR_GRAY2BGR)
        elif view_name == "edges":
            output = cv2.cvtColor(images["edges"], cv2.COLOR_GRAY2BGR)
        elif view_name == "contours":
            output = frame.copy()
            cv2.drawContours(output, [candidate["contour"] for candidate in candidates], -1, (255, 0, 255), 1)
        else:
            output = frame.copy()

        self.annotate(output, roi, candidates, selected)
        if tracker is not None:
            cv2.putText(output, f"Tracking: {tracker.status}  ID: {tracker.track_id or '-'}",
                        (10, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2, cv2.LINE_AA)
        diagnostics = {
            "candidate": selected,
            "candidate_count": len(candidates),
            "roi": roi,
            "view": view_name,
            "track_status": tracker.status if tracker is not None else "detection_only",
            "track_reason": tracker.reason if tracker is not None else "largest_candidate",
            "track_id": tracker.track_id if tracker is not None else None,
        }
        return output, diagnostics


class VideoFileWorker(QObject):
    frameReady = Signal(object, int, float)
    statusChanged = Signal(str)
    logAdded = Signal(str)
    loopRestarted = Signal()
    finished = Signal()

    def __init__(self, args):
        super().__init__()
        self.args = args
        self.stop_requested = False
        self.pause_requested = False
        self.yolo = None
        self.logged_empty_detection_hint = False
        self.logged_first_detection = False
        self.latest_detections = []
        self.frame_index = 0
        self.detection_future = None
        self.detector_executor = None
        self.class_filter_ids = None
        self.last_detection_time = 0.0
        self.last_detection_log = ""
        self.last_detection_log_time = 0.0

    def resolve_model_path(self, model_path):
        if not model_path:
            return EMPFAENGER_DIR / "runs" / "detect" / "train" / "weights" / "best.pt"

        raw_path = Path(model_path).expanduser()
        if raw_path.is_absolute():
            return raw_path

        for base_dir in (Path.cwd(), BODENSTATION_DIR, EMPFAENGER_DIR):
            candidate = base_dir / raw_path
            if candidate.exists():
                return candidate.resolve()

        return (BODENSTATION_DIR / raw_path).resolve()

    def load_yolo(self, model_path):
        yolo_class = get_yolo_class()
        if yolo_class is None:
            self.logAdded.emit("Ultralytics/YOLO ist nicht installiert. Video laeuft ohne Erkennung.")
            return None

        model_file = self.resolve_model_path(model_path)

        if not model_file.exists():
            self.logAdded.emit(f"YOLO-Modell nicht gefunden: {model_file}. Video laeuft ohne Erkennung.")
            return None

        try:
            self.logAdded.emit(f"YOLO-Modell wird geladen: {model_file}")
            model = yolo_class(str(model_file))
            names = getattr(model, "names", {})
            if names:
                classes = ", ".join(str(name) for name in names.values())
                self.logAdded.emit(f"YOLO-Klassen: {classes}")
            return model
        except Exception as exc:
            self.logAdded.emit(f"YOLO-Modell konnte nicht geladen werden: {exc}")
            return None

    def resolve_class_filter(self):
        raw_filter = self.args.classes.strip()
        if not raw_filter:
            return None

        names = getattr(self.yolo, "names", {}) if self.yolo is not None else {}
        names_by_id = {int(class_id): str(name) for class_id, name in names.items()}
        ids_by_name = {name.lower(): class_id for class_id, name in names_by_id.items()}
        selected_ids = []
        unknown_tokens = []

        for token in [part.strip() for part in raw_filter.split(",") if part.strip()]:
            if token.isdigit():
                class_id = int(token)
                if class_id in names_by_id:
                    selected_ids.append(class_id)
                else:
                    unknown_tokens.append(token)
                continue

            class_id = ids_by_name.get(token.lower())
            if class_id is None:
                unknown_tokens.append(token)
            else:
                selected_ids.append(class_id)

        unique_ids = []
        for class_id in selected_ids:
            if class_id not in unique_ids:
                unique_ids.append(class_id)

        if unknown_tokens:
            self.logAdded.emit(f"Unbekannte YOLO_CLASSES ignoriert: {', '.join(unknown_tokens)}")

        if not unique_ids:
            self.logAdded.emit("YOLO-Klassenfilter ist leer. Es werden keine Objekte angezeigt.")
            return []

        selected_names = [names_by_id.get(class_id, str(class_id)) for class_id in unique_ids]
        self.logAdded.emit(f"YOLO-Klassenfilter aktiv: {', '.join(selected_names)}")
        return unique_ids

    def extract_detections(self, result):
        boxes = getattr(result, "boxes", None)
        if boxes is None or len(boxes) == 0:
            return []

        detections = []
        names = getattr(self.yolo, "names", {}) if self.yolo is not None else {}

        for xyxy, conf, cls in zip(boxes.xyxy, boxes.conf, boxes.cls):
            x1, y1, x2, y2 = [int(value) for value in xyxy.detach().cpu().tolist()]
            confidence = float(conf.detach().cpu().item())
            class_id = int(cls.detach().cpu().item())
            if self.class_filter_ids is not None and class_id not in self.class_filter_ids:
                continue
            label = str(names.get(class_id, class_id))
            detections.append((x1, y1, x2, y2, confidence, label))

        return detections

    def detect_frame(self, frame, frame_index, video_time):
        if self.class_filter_ids == []:
            return frame_index, video_time, []

        predict_args = {
            "conf": self.args.conf,
            "imgsz": self.args.yolo_imgsz,
            "verbose": False,
        }
        if self.class_filter_ids is not None:
            predict_args["classes"] = self.class_filter_ids

        results = self.yolo(frame, **predict_args)
        return frame_index, video_time, self.extract_detections(results[0])

    def collect_detection_result(self):
        if self.detection_future is None or not self.detection_future.done():
            return

        try:
            detected_frame_index, video_time, detections = self.detection_future.result()
            now = time.monotonic()
            detection_count = len(detections)
            if detection_count > 0 and not self.logged_first_detection:
                self.logAdded.emit(f"YOLO erkennt Objekte: {detection_count}")
                self.logged_first_detection = True
            if detection_count > 0:
                self.latest_detections = detections
                self.last_detection_time = now
                self.log_detection_summary(detections, now, detected_frame_index, video_time)
            elif detection_count == 0 and not self.logged_empty_detection_hint:
                self.logAdded.emit(
                    "YOLO laeuft, aber im aktuellen Video wurde noch kein passendes Objekt gefunden."
                )
                self.logged_empty_detection_hint = True
            elif now - self.last_detection_time > self.args.detection_hold:
                self.latest_detections = []
        except Exception as exc:
            self.logAdded.emit(f"YOLO-Fehler: {exc}. Erkennung wird deaktiviert.")
            self.yolo = None
        finally:
            self.detection_future = None

    def log_detection_summary(self, detections, now, frame_index, video_time):
        summary_parts = [
            f"{label} {confidence:.2f}"
            for _, _, _, _, confidence, label in detections[:6]
        ]
        if len(detections) > 6:
            summary_parts.append(f"+{len(detections) - 6} weitere")

        summary = ", ".join(summary_parts)
        if summary == self.last_detection_log and now - self.last_detection_log_time < 1.0:
            return

        self.logAdded.emit(f"Frame {frame_index} ({video_time:.1f}s): {summary}")
        self.last_detection_log = summary
        self.last_detection_log_time = now

    def maybe_start_detection(self, frame, detect_every, fps):
        if self.yolo is None or self.detector_executor is None:
            return

        if self.detection_future is not None:
            return

        if self.frame_index % detect_every != 0:
            return

        video_time = self.frame_index / fps
        self.detection_future = self.detector_executor.submit(
            self.detect_frame,
            frame.copy(),
            self.frame_index,
            video_time,
        )

    def draw_detections(self, frame):
        for x1, y1, x2, y2, confidence, label in self.latest_detections:
            cv2.rectangle(frame, (x1, y1), (x2, y2), (40, 220, 80), 2)
            text = f"{label} {confidence:.2f}"
            text_size, _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
            text_width, text_height = text_size
            cv2.rectangle(
                frame,
                (x1, max(0, y1 - text_height - 8)),
                (x1 + text_width + 8, y1),
                (40, 220, 80),
                -1,
            )
            cv2.putText(
                frame,
                text,
                (x1 + 4, max(text_height + 2, y1 - 5)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 0, 0),
                2,
                cv2.LINE_AA,
            )
        return frame

    def stop(self):
        self.stop_requested = True
        self.pause_requested = False

    def set_paused(self, paused):
        self.pause_requested = paused

    def run(self):
        if not self.args.video_file:
            self.logAdded.emit("Keine Videodatei gesetzt. Setze VIDEO_FILE oder nutze --video-file.")
            self.statusChanged.emit(STATUS[3])
            self.finished.emit()
            return

        video_path = Path(self.args.video_file).expanduser().resolve()
        if not video_path.exists():
            self.logAdded.emit(f"Videodatei nicht gefunden: {video_path}")
            self.statusChanged.emit(STATUS[3])
            self.finished.emit()
            return

        self.logAdded.emit(f"Videodatei wird geoeffnet: {video_path}")
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            self.logAdded.emit("OpenCV konnte die Videodatei nicht oeffnen.")
            self.statusChanged.emit(STATUS[3])
            self.finished.emit()
            return

        fps = cap.get(cv2.CAP_PROP_FPS)
        if not fps or fps <= 1:
            fps = 30.0
        frame_skip = max(1, self.args.frame_skip)
        display_fps = max(1.0, fps / frame_skip)
        frame_delay = 1.0 / display_fps
        self.logAdded.emit(f"Video-FPS: {fps:.2f}")
        if frame_skip > 1:
            self.logAdded.emit(f"Frame-Skip aktiv: zeige jedes {frame_skip}. Frame.")
        self.statusChanged.emit(STATUS[1])
        detect_every = max(1, self.args.detect_every)
        if self.args.use_yolo:
            self.yolo = self.load_yolo(self.args.yolo_model)
            if self.yolo is not None:
                self.class_filter_ids = self.resolve_class_filter()
                self.detector_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
                self.logAdded.emit(
                    f"YOLO aktiv: asynchron, jedes {detect_every}. Frame, imgsz={self.args.yolo_imgsz}, Box-Haltezeit={self.args.detection_hold:.1f}s."
                )
        else:
            self.logAdded.emit("YOLO ist deaktiviert. Klassische Bildverarbeitung wird separat in der Oberflaeche angewendet.")

        try:
            while not self.stop_requested:
                while self.pause_requested and not self.stop_requested:
                    time.sleep(0.03)

                started = time.perf_counter()
                ok, frame = cap.read()

                if not ok:
                    if self.args.loop:
                        self.logAdded.emit("Videoende erreicht. Starte wieder von vorne.")
                        self.loopRestarted.emit()
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        self.frame_index = 0
                        continue
                    break

                if self.yolo is not None:
                    self.collect_detection_result()
                    self.maybe_start_detection(frame, detect_every, fps)
                    frame = self.draw_detections(frame)

                self.frameReady.emit(frame, self.frame_index, self.frame_index / fps)
                self.frame_index += 1

                for _ in range(frame_skip - 1):
                    if cap.grab():
                        self.frame_index += 1

                elapsed = time.perf_counter() - started
                sleep_time = frame_delay - elapsed
                if sleep_time > 0:
                    time.sleep(sleep_time)
        finally:
            if self.detector_executor is not None:
                self.detector_executor.shutdown(wait=False, cancel_futures=True)
                self.detector_executor = None
            cap.release()
            self.statusChanged.emit(STATUS[0])
            self.finished.emit()


class ClassicSettingsDialog(QDialog):
    """Preview on a frozen frame; only Apply changes the measurement pipeline."""

    def __init__(self, args, frame, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Klassische Bildverarbeitung einstellen")
        self.preview_frame = frame.copy() if frame is not None else None
        self.preview_args = SimpleNamespace(**vars(args))
        self.controls = {}
        layout = QVBoxLayout(self)
        form = QFormLayout()
        for name, label, minimum, maximum, default in SETTING_FIELDS:
            control = QDoubleSpinBox() if isinstance(default, float) else QSpinBox()
            control.setRange(minimum, maximum)
            if isinstance(default, float):
                control.setDecimals(1)
                control.setSingleStep(0.5)
            control.setValue(getattr(args, name))
            self.controls[name] = control
            control.valueChanged.connect(self.refresh_preview)
            form.addRow(label, control)
        layout.addLayout(form)
        self.preview_label = QLabel()
        self.preview_label.setMinimumSize(640, 180)
        self.preview_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.preview_label)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        profile_row = QHBoxLayout()
        for title, callback in (("Profil laden", self.load_profile),
                                ("Profil speichern", self.save_profile),
                                ("Standardwerte", self.reset_defaults)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            profile_row.addWidget(button)
        layout.addLayout(profile_row)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Uebernehmen")
        self.buttons.button(QDialogButtonBox.Cancel).setText("Abbrechen")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.refresh_preview()

    def values(self):
        return validate_settings({name: control.value() for name, control in self.controls.items()})

    def refresh_preview(self):
        try:
            values = self.values()
        except ValueError as exc:
            self.feedback.setText(str(exc))
            self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)
            return
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(True)
        for name, value in values.items():
            setattr(self.preview_args, name, value)
        if self.preview_frame is None:
            self.preview_label.setText("Fuer eine Vorschau zuerst ein Video starten.")
            self.feedback.setText("Parameter gueltig. Alle Koordinaten beziehen sich auf das Anzeigebild.")
            return
        processor = ClassicBoatProcessor(self.preview_args)
        overlay, diagnostics = processor.process(self.preview_frame.copy(), "overlay")
        mask, _ = processor.process(self.preview_frame.copy(), "morph")
        combined = numpy.hstack((overlay, mask))
        rgb = cv2.cvtColor(combined, cv2.COLOR_BGR2RGB)
        image = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy()
        self.preview_label.setPixmap(QPixmap.fromImage(image).scaled(640, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.feedback.setText(
            f"Links: Overlay. Rechts: Morphologie. Kandidaten: {diagnostics['candidate_count']}. "
            "Vorschau auf einem festen Frame; es werden keine Messpunkte gespeichert."
        )

    def reset_defaults(self):
        self.set_values({name: default for name, _, _, _, default in SETTING_FIELDS})

    def set_values(self, values):
        for name, control in self.controls.items():
            control.blockSignals(True)
            control.setValue(values[name])
            control.blockSignals(False)
        self.refresh_preview()

    def load_profile(self):
        path, _ = QFileDialog.getOpenFileName(self, "Parameterprofil laden", str(BASE_DIR), "JSON (*.json)")
        if not path:
            return
        try:
            profile = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(profile, dict) or profile.get("schema_version") != 1:
                raise ValueError("Unbekanntes Profilformat.")
            self.set_values(validate_settings(profile.get("parameters")))
        except (OSError, ValueError) as exc:
            self.feedback.setText(f"Profil konnte nicht geladen werden: {exc}")

    def save_profile(self):
        try:
            values = self.values()
        except ValueError as exc:
            self.feedback.setText(str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(self, "Parameterprofil speichern", str(BASE_DIR / "classic_profile.json"), "JSON (*.json)")
        if not path:
            return
        try:
            Path(path).write_text(json.dumps({"schema_version": 1, "parameters": values}, indent=2) + "\n", encoding="utf-8")
            self.feedback.setText(f"Profil gespeichert: {path}")
        except OSError as exc:
            self.feedback.setText(f"Profil konnte nicht gespeichert werden: {exc}")


class VideoSandboxWidget(QWidget):
    def __init__(self, args):
        super().__init__()
        self.args = args
        self.worker = None
        self.thread = None
        self.current_status = STATUS[0]
        self.is_recording_requested = False
        self.was_recording_requested = False
        self.is_recording = False
        self.out = None
        self.fourcc = cv2.VideoWriter_fourcc(*"XVID")
        self.log_lines = []
        self.current_canvas_frame = None
        self.manual_selection_active = False
        self.manual_dragging = False
        self.manual_selection_origin = QPoint()
        self.manual_tracker = None
        self.manual_tracker_label = args.manual_label
        self.manual_tracker_log_time = 0.0
        self.manual_track_frame_index = 0
        self.is_paused = False
        self.resume_after_manual_selection = False
        self.classic_processor = ClassicBoatProcessor(args)
        self.classic_tracker = ClassicTargetTracker()
        self.classic_frame_records = []
        self.current_frame_index = None
        self.current_video_time = None
        self.last_tracking_status = None
        self.latest_measurement_status = "searching"
        self.classic_log_time = 0.0
        self.classic_last_log_key = None
        self.classic_no_candidate_logged = False
        self.classic_measurements = []
        self.trajectory_points = []
        self.classic_measurement_index = 0
        self.classic_loop_index = 0
        self.classic_segment_index = 0
        self.map_margin = 16
        self.calibration = None
        self.calibration_registry = {}

        self.resize(1180, 720)
        self.setMinimumSize(980, 620)
        self.setWindowTitle("Drohne-App Sandbox")
        self.setFont(QFont("Segoe UI", 10))
        self.setStyleSheet(
            "QWidget { font-size: 13px; }"
            "QPushButton { min-height: 34px; padding: 0 12px; }"
            "QPushButton:disabled { color: #777777; }"
            "QListWidget { background-color: white; border: 1px solid #d6d6d6; "
            "font-family: Consolas; font-size: 11px; }"
        )

        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(12, 12, 12, 12)
        root_layout.setSpacing(12)

        video_panel = QWidget(self)
        video_layout = QVBoxLayout(video_panel)
        video_layout.setContentsMargins(0, 0, 0, 0)
        video_layout.setSpacing(10)

        title = QLabel("Video-Sandbox · klassische Bildverarbeitung")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 24px; font-weight: bold;")
        video_layout.addWidget(title)

        self.video_view = QGraphicsView()
        self.video_view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.video_view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.video_view.setAlignment(Qt.AlignCenter)
        self.video_view.setMinimumSize(640, 360)
        self.video_view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.video_view.setStyleSheet("background: #000000; border: 1px solid #222222;")
        self.video_view.viewport().installEventFilter(self)
        self.rubber_band = QRubberBand(QRubberBand.Rectangle, self.video_view.viewport())
        video_layout.addWidget(self.video_view, 1)

        map_title = self.map_title = QLabel("Kartenansicht · Bildkoordinaten (Pixel)")
        map_title.setStyleSheet("font-size: 14px; font-weight: bold;")
        video_layout.addWidget(map_title)

        self.map_label = QLabel()
        self.map_label.setMinimumHeight(135)
        self.map_label.setMaximumHeight(170)
        self.map_label.setAlignment(Qt.AlignCenter)
        self.map_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.map_label.setStyleSheet("background: #111111; border: 1px solid #222222;")
        video_layout.addWidget(self.map_label)

        root_layout.addWidget(video_panel, 1)
        self.setup_logs_panel()
        self.setup_controls_panel()
        root_layout.addWidget(self.logs_panel)

        self.scene = QGraphicsScene()
        self.scene.setSceneRect(0, 0, self.args.display_width, self.args.display_height)
        self.video_view.setScene(self.scene)
        self.pixmap_item = self.scene.addPixmap(QPixmap())
        self.update_map_view()

        self.connect_button.clicked.connect(self.toggle_video)
        self.record_button.clicked.connect(self.start_recording)
        self.stop_record_button.clicked.connect(self.stop_recording)
        self.pause_button.clicked.connect(self.toggle_pause)
        self.manual_track_button.clicked.connect(self.activate_manual_selection)
        self.clear_tracking_button.clicked.connect(self.clear_manual_tracking)
        if args.calibration_model is not None:
            self.apply_calibration(args.calibration_model)

    def setup_logs_panel(self):
        self.logs_panel = QWidget(self)
        self.logs_panel.setObjectName("logsPanel")
        self.logs_panel.setMinimumWidth(340)
        self.logs_panel.setMaximumWidth(390)
        self.logs_panel.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.logs_panel.setStyleSheet(
            "QWidget#logsPanel { background-color: #f7f7f7; border: 1px solid #cfcfcf; }"
        )

        panel_layout = QVBoxLayout(self.logs_panel)
        panel_layout.setContentsMargins(12, 12, 12, 12)
        panel_layout.setSpacing(10)
        self.logs_layout = panel_layout

        title = QLabel("Logs")
        title.setStyleSheet("font-size: 14px; font-weight: bold; border: none;")
        panel_layout.addWidget(title)

        self.logs_checkbox = QCheckBox("Logs anzeigen")
        self.logs_checkbox.setStyleSheet("border: none;")
        self.logs_checkbox.stateChanged.connect(self.toggle_logs)
        panel_layout.addWidget(self.logs_checkbox)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.copy_logs_button = QPushButton("Kopieren")
        self.save_logs_button = QPushButton("Speichern")
        self.clear_logs_button = QPushButton("Leeren")
        self.copy_logs_button.clicked.connect(self.copy_logs)
        self.save_logs_button.clicked.connect(self.save_logs)
        self.clear_logs_button.clicked.connect(self.clear_logs)
        actions.addWidget(self.copy_logs_button)
        actions.addWidget(self.save_logs_button)
        actions.addWidget(self.clear_logs_button)
        panel_layout.addLayout(actions)

        self.logs_text = QListWidget()
        self.logs_text.setWordWrap(True)
        self.logs_text.setSelectionMode(QAbstractItemView.ExtendedSelection)
        panel_layout.addWidget(self.logs_text, 1)
        self.logs_checkbox.setChecked(True)

    def setup_controls_panel(self):
        self.controls_panel = QWidget(self.logs_panel)
        self.controls_panel.setObjectName("controlsPanel")
        self.controls_panel.setStyleSheet(
            "QWidget#controlsPanel { background-color: #ffffff; border: 1px solid #d6d6d6; }"
            "QPushButton { min-height: 36px; padding: 0 14px; font-size: 13px; }"
            "QComboBox { min-height: 30px; padding: 0 8px; }"
            "QLabel { border: none; font-size: 13px; }"
        )

        layout = QVBoxLayout(self.controls_panel)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(9)

        title = QLabel("Steuerung")
        title.setStyleSheet("font-size: 14px; font-weight: bold;")

        status_title = QLabel("Verbindungsstatus")
        self.status_value_label = QLabel(STATUS[0])
        self.status_display = self.status_value_label
        self.status_value_label.setMinimumWidth(95)
        self.status_value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        status_row = QHBoxLayout()
        status_row.addWidget(status_title)
        status_row.addStretch(1)
        status_row.addWidget(self.status_value_label)

        self.connect_button = QPushButton("Verbinden")
        self.video_file_button = QPushButton("Video auswaehlen")
        self.video_file_button.clicked.connect(self.select_video_file)
        self.pause_button = QPushButton("Pause")
        self.record_button = QPushButton("Aufnehmen")
        self.stop_record_button = QPushButton("Stop")
        self.manual_track_button = QPushButton("Boot markieren")
        self.clear_tracking_button = QPushButton("Tracking loeschen")
        classic_title = QLabel("Bildverarbeitung")
        classic_title.setStyleSheet("font-weight: bold; margin-top: 4px;")
        self.classic_checkbox = QCheckBox("Klassisch aktiv")
        self.classic_checkbox.setStyleSheet("border: none;")
        self.classic_checkbox.setChecked(self.args.use_classic)
        self.classic_view_combo = QComboBox()
        selected_view = (self.args.classic_view or "overlay").lower()
        selected_index = 0
        for index, (label, value) in enumerate(CLASSIC_VIEW_OPTIONS):
            self.classic_view_combo.addItem(label, value)
            if value == selected_view:
                selected_index = index
        self.classic_view_combo.setCurrentIndex(selected_index)
        self.classic_view_combo.setEnabled(self.args.use_classic)
        self.classic_checkbox.stateChanged.connect(self.on_classic_enabled_changed)
        self.classic_view_combo.currentIndexChanged.connect(self.on_classic_view_changed)
        self.classic_settings_button = QPushButton("Erkennung einstellen / Profile")
        self.classic_settings_button.clicked.connect(self.edit_classic_settings)
        self.restart_classic_tracking_button = QPushButton("Ziel neu erfassen")
        self.restart_classic_tracking_button.clicked.connect(self.restart_classic_tracking)
        self.tracking_status_label = QLabel("Tracking: searching")
        mapping_title = QLabel("Kartierung")
        mapping_title.setStyleSheet("font-weight: bold; margin-top: 4px;")
        self.trajectory_checkbox = QCheckBox("Linie im Video")
        self.trajectory_checkbox.setStyleSheet("border: none;")
        self.trajectory_checkbox.setChecked(False)
        self.save_measurements_button = QPushButton("CSV speichern")
        self.clear_measurements_button = QPushButton("Punkte loeschen")
        self.save_measurements_button.clicked.connect(self.save_classic_measurements)
        self.clear_measurements_button.clicked.connect(self.clear_classic_measurements)
        self.save_frame_records_button = QPushButton("Frameprotokoll speichern")
        self.save_frame_records_button.clicked.connect(self.save_frame_records)
        self.calibration_status_label = QLabel("Keine Kalibrierung: Pixelkarte")
        self.calibration_status_label.setWordWrap(True)
        self.calibration_button = QPushButton("Bodenebene kalibrieren")
        self.calibration_load_button = QPushButton("Kalibrierung laden")
        self.calibration_clear_button = QPushButton("Pixelkarte verwenden")
        self.calibration_button.clicked.connect(self.edit_calibration)
        self.calibration_load_button.clicked.connect(self.load_calibration)
        self.calibration_clear_button.clicked.connect(self.clear_calibration)
        self.reference_button = QPushButton("Videoreferenzen markieren")
        self.reference_button.clicked.connect(self.edit_references)
        measurement_row = QHBoxLayout()
        measurement_row.setSpacing(6)
        measurement_row.addWidget(self.save_measurements_button)
        measurement_row.addWidget(self.clear_measurements_button)
        self.connect_button.setMinimumHeight(44)
        self.connect_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.pause_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.record_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.stop_record_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.manual_track_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.clear_tracking_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.connect_button.setStyleSheet("background-color: #1f8f3a; color: white; font-weight: bold;")
        self.pause_button.setEnabled(False)

        record_row = QHBoxLayout()
        record_row.setSpacing(6)
        record_row.addWidget(self.record_button)
        record_row.addWidget(self.stop_record_button)

        layout.addWidget(title)
        layout.addLayout(status_row)
        layout.addWidget(self.video_file_button)
        layout.addWidget(self.connect_button)
        layout.addWidget(self.pause_button)
        layout.addLayout(record_row)
        layout.addWidget(self.manual_track_button)
        layout.addWidget(self.clear_tracking_button)
        layout.addWidget(classic_title)
        layout.addWidget(self.classic_checkbox)
        layout.addWidget(self.classic_view_combo)
        layout.addWidget(self.classic_settings_button)
        layout.addWidget(self.tracking_status_label)
        layout.addWidget(self.restart_classic_tracking_button)
        layout.addWidget(mapping_title)
        layout.addWidget(self.trajectory_checkbox)
        layout.addLayout(measurement_row)
        layout.addWidget(self.save_frame_records_button)
        layout.addWidget(self.calibration_status_label)
        layout.addWidget(self.calibration_button)
        layout.addWidget(self.calibration_load_button)
        layout.addWidget(self.calibration_clear_button)
        layout.addWidget(self.reference_button)

        controls_scroll = QScrollArea(self.logs_panel)
        controls_scroll.setWidgetResizable(True)
        controls_scroll.setWidget(self.controls_panel)
        controls_scroll.setMinimumHeight(320)
        controls_scroll.setMaximumHeight(530)
        self.logs_layout.insertWidget(0, controls_scroll, 2)

    def select_video_file(self):
        if self.thread is not None:
            self.add_log("Zum Videowechsel zuerst Trennen klicken.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Testvideo auswaehlen", str(BASE_DIR),
                                            "Videos (*.mp4 *.avi *.mov *.mkv);;Alle Dateien (*)")
        if path:
            self.args.video_file = path
            self.clear_calibration()
            self.current_canvas_frame = None
            self.start_measurement_segment()
            self.add_log(f"Video ausgewaehlt: {path}")

    def start_measurement_segment(self):
        self.classic_segment_index += 1
        self.trajectory_points.clear()
        self.classic_tracker.reset()
        self.last_tracking_status = None
        self.latest_measurement_status = "searching"
        if hasattr(self, "tracking_status_label"):
            self.tracking_status_label.setText("Tracking: searching")
        self.update_map_view()

    def restart_classic_tracking(self):
        self.start_measurement_segment()
        self.add_log("Ziel neu erfassen: Warte auf einen eindeutigen, stabilen Kandidaten.")

    def apply_calibration(self, calibration):
        calibration.validate_context(video_digest(self.args.video_file), [self.args.display_width, self.args.display_height])
        self.calibration = calibration
        self.calibration_registry[calibration.calibration_id] = calibration.to_dict()
        label = "Synthetische Demo (m)" if calibration.unit == "synthetic_m" else "Lokale Bodenkoordinaten (m)"
        self.calibration_status_label.setText(f"{label}; Kontrollfehler max. {calibration.control_errors.max():.4f} m")
        self.map_title.setText(f"Kartenansicht · {label}")
        self.map_label.setMaximumHeight(260)
        self.map_label.setMinimumHeight(220)
        self.start_measurement_segment()

    def clear_calibration(self):
        self.calibration = None
        self.calibration_status_label.setText("Keine Kalibrierung: Pixelkarte")
        self.map_title.setText("Kartenansicht · Bildkoordinaten (Pixel)")
        self.map_label.setMinimumHeight(135)
        self.map_label.setMaximumHeight(170)
        self.start_measurement_segment()

    def load_calibration(self):
        if not self.args.video_file:
            self.add_log("Zuerst die zugehoerige Videodatei auswaehlen.")
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Kalibrierung laden", str(BASE_DIR), "JSON (*.json)")
        if filename:
            try:
                self.apply_calibration(PlanarCalibration.load(filename))
            except (OSError, ValueError) as exc:
                self.add_log(f"Kalibrierung nicht geladen: {exc}")

    def edit_calibration(self):
        if self.current_canvas_frame is None or self.current_frame_index is None:
            self.add_log("Fuer die Kalibrierung zuerst ein Video starten und einen Referenzframe waehlen.")
            return
        resume = self.worker is not None and not self.is_paused
        if resume:
            self.set_paused(True, log_message=False)
        try:
            dialog = CalibrationDialog(self.current_canvas_frame, video_digest(self.args.video_file),
                                       self.current_frame_index, self.calibration, self)
            if dialog.exec() == QDialog.Accepted:
                self.apply_calibration(dialog.calibration)
        except (OSError, ValueError) as exc:
            self.add_log(f"Kalibrierung nicht angewendet: {exc}")
        finally:
            if resume and self.worker is not None:
                self.set_paused(False, log_message=False)

    def edit_references(self):
        if not self.args.video_file:
            self.add_log("Fuer Referenzmarkierungen zuerst ein Video auswaehlen.")
            return
        resume = self.worker is not None and not self.is_paused
        if resume:
            self.set_paused(True, log_message=False)
        try:
            dialog = ReferenceDialog(self.args.video_file, [self.args.display_width, self.args.display_height],
                                     fit_frame_to_canvas, self.current_frame_index or 0, self)
            dialog.exec()
        except (OSError, ValueError) as exc:
            self.add_log(f"Referenzmarkierung nicht geoeffnet: {exc}")
        finally:
            if resume and self.worker is not None:
                self.set_paused(False, log_message=False)

    def ground_measurement(self, candidate):
        calibration = self.calibration
        point = calibration.project(candidate["measurement_point"]) if calibration and candidate else None
        status = "pixel_only" if calibration is None else ("no_measurement" if candidate is None else
                                                           ("inside_reference_area" if point is not None else "outside_reference_area"))
        return {"calibration_id": calibration.calibration_id if calibration else None,
                "ground_unit": calibration.unit if calibration else None,
                "mapping_status": status, "ground_x_m": float(point[0]) if point is not None else None,
                "ground_y_m": float(point[1]) if point is not None else None}

    def edit_classic_settings(self):
        resume = self.worker is not None and not self.is_paused
        if resume:
            self.set_paused(True, log_message=False)
        dialog = ClassicSettingsDialog(self.args, self.current_canvas_frame, self)
        if dialog.exec() == QDialog.Accepted:
            values = dialog.values()
            if values != settings_from_args(self.args):
                for name, value in values.items():
                    setattr(self.args, name, value)
                self.start_measurement_segment()
                self.add_log("Erkennung angepasst; neuer Messabschnitt. Bisherige CSV-Messpunkte bleiben erhalten.")
        if resume and self.worker is not None:
            self.set_paused(False, log_message=False)

    def add_log(self, text):
        timestamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{timestamp}] {text}"
        self.log_lines.append(line)
        self.logs_text.addItem(QListWidgetItem(line))
        self.logs_text.scrollToBottom()

    def selected_or_all_logs(self):
        selected_items = self.logs_text.selectedItems()
        if selected_items:
            return "\n".join(item.text() for item in selected_items)
        return "\n".join(self.log_lines)

    def copy_logs(self):
        text = self.selected_or_all_logs()
        if not text:
            self.add_log("Keine Logs zum Kopieren.")
            return
        QApplication.clipboard().setText(text)
        self.add_log("Logs kopiert.")

    def save_logs(self):
        default_name = BASE_DIR / f"logs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        file_name, _ = QFileDialog.getSaveFileName(
            self,
            "Logs speichern",
            str(default_name),
            "Textdateien (*.txt);;Alle Dateien (*.*)",
        )
        if not file_name:
            return
        Path(file_name).write_text("\n".join(self.log_lines) + "\n", encoding="utf-8")
        self.add_log(f"Logs gespeichert: {file_name}")

    def clear_logs(self):
        self.log_lines.clear()
        self.logs_text.clear()
        self.add_log("Logs geleert.")

    def toggle_logs(self, state):
        self.logs_text.setVisible(state == Qt.Checked.value)

    def current_classic_view(self):
        if hasattr(self, "classic_view_combo"):
            view = self.classic_view_combo.currentData()
            if view:
                return str(view)
        return self.args.classic_view or "overlay"

    def on_classic_enabled_changed(self, state):
        enabled = state == Qt.Checked.value
        self.args.use_classic = enabled
        self.classic_view_combo.setEnabled(enabled)
        self.classic_no_candidate_logged = False
        self.start_measurement_segment()
        if enabled:
            self.add_log(
                "Klassische Bildverarbeitung aktiviert: Grau -> Gauss -> Maske -> Morphologie -> Konturen."
            )
        else:
            self.add_log("Klassische Bildverarbeitung deaktiviert.")

    def on_classic_view_changed(self, _index):
        view = self.current_classic_view()
        self.args.classic_view = view
        self.add_log(f"Klassische Ansicht: {self.classic_view_combo.currentText()}")

    def process_classic_frame(self, frame, view_name, frame_index=None, video_time=None):
        # A direct still-image preview has no source clock and stays detection-only.
        tracker = self.classic_tracker if video_time is not None else None
        output, diagnostics = self.classic_processor.process(frame, view_name, tracker, video_time)
        diagnostics.update(frame_index=frame_index, video_time_seconds=video_time)
        self.record_classic_measurement(diagnostics)
        status = diagnostics["track_status"]
        self.tracking_status_label.setText(f"Tracking: {status}  ID: {diagnostics['track_id'] or '-'}")
        if tracker is not None and status != self.last_tracking_status:
            self.add_log(f"Tracking: {status} ({diagnostics['track_reason']})")
            self.last_tracking_status = status
        return output, diagnostics

    def apply_classic_processing(self, frame):
        output, diagnostics = self.process_classic_frame(frame, self.current_classic_view(),
                                                       self.current_frame_index, self.current_video_time)
        self.draw_trajectory(output)
        self.update_map_view()
        self.log_classic_diagnostics(diagnostics)
        return output

    def record_classic_measurement(self, diagnostics):
        candidate = diagnostics.get("candidate")
        ground = self.ground_measurement(candidate)
        self.latest_measurement_status = diagnostics.get("track_status", "detection_only")
        self.classic_frame_records.append({
            "frame_index": diagnostics.get("frame_index"),
            "video_time_seconds": diagnostics.get("video_time_seconds"),
            "loop": self.classic_loop_index, "segment": self.classic_segment_index,
            "video_file": str(Path(self.args.video_file).resolve()) if self.args.video_file else "",
            "candidate_count": diagnostics.get("candidate_count", 0),
            "measured": int(candidate is not None),
            "track_status": diagnostics.get("track_status", "detection_only"),
            "track_reason": diagnostics.get("track_reason", "largest_candidate"),
            "track_id": diagnostics.get("track_id"),
            "measurement_x": candidate["measurement_point"][0] if candidate else None,
            "measurement_y": candidate["measurement_point"][1] if candidate else None,
            **self.refinement_record(candidate),
        })
        self.classic_frame_records[-1].update(settings_from_args(self.args))
        self.classic_frame_records[-1].update(ground)
        self.classic_frame_records[-1].update(canvas_width=self.args.display_width,
                                             canvas_height=self.args.display_height)
        self.classic_frame_records[-1].update({f"tracking_{key}": value for key, value in asdict(self.classic_tracker.config).items()})
        if candidate is None:
            if self.trajectory_points and self.trajectory_points[-1] is not None:
                self.trajectory_points.append(None)
            return

        x, y, width, height = candidate["bbox"]
        center_x, center_y = candidate["center"]
        measurement_x, measurement_y = candidate["measurement_point"]
        roi_x1, roi_y1, roi_x2, roi_y2 = diagnostics.get(
            "roi",
            (0, 0, self.args.display_width, self.args.display_height),
        )
        roi_measurement_x = roi_x2 - measurement_x
        roi_measurement_y = roi_y2 - measurement_y
        self.classic_measurement_index += 1
        row = {
            "index": self.classic_measurement_index,
            "frame_index": diagnostics.get("frame_index"),
            "video_time_seconds": diagnostics.get("video_time_seconds"),
            "track_id": diagnostics.get("track_id"),
            "track_status": diagnostics.get("track_status", "detection_only"),
            "timestamp": datetime.now().isoformat(timespec="milliseconds"),
            "loop": self.classic_loop_index,
            "segment": self.classic_segment_index,
            "video_file": str(Path(self.args.video_file).resolve()) if self.args.video_file else "",
            "canvas_width": self.args.display_width,
            "canvas_height": self.args.display_height,
            "label": self.args.classic_label,
            "origin": "roi_bottom_right",
            "roi_axis_x": "left",
            "roi_axis_y": "up",
            "roi_origin_x": roi_x2,
            "roi_origin_y": roi_y2,
            "roi_w": roi_x2 - roi_x1,
            "roi_h": roi_y2 - roi_y1,
            "bbox_x": x,
            "bbox_y": y,
            "bbox_w": width,
            "bbox_h": height,
            "center_x": center_x,
            "center_y": center_y,
            "measurement_x": measurement_x,
            "measurement_y": measurement_y,
            "roi_measurement_x": roi_measurement_x,
            "roi_measurement_y": roi_measurement_y,
            "area": round(candidate["area"], 2),
            "view": diagnostics.get("view", ""),
            **self.refinement_record(candidate),
        }
        row.update(settings_from_args(self.args))
        row.update(ground)
        row.update({f"tracking_{key}": value for key, value in asdict(self.classic_tracker.config).items()})
        self.classic_measurements.append(row)
        self.trajectory_points.append((measurement_x, measurement_y))

        if len(self.trajectory_points) > 600:
            self.trajectory_points = self.trajectory_points[-600:]

    @staticmethod
    def refinement_record(candidate):
        seed = candidate.get("seed_measurement_point", candidate["measurement_point"]) if candidate else (None, None)
        box = candidate.get("measurement_bbox", candidate["bbox"]) if candidate else (None,)*4
        return dict(seed_measurement_x=seed[0], seed_measurement_y=seed[1],
                    measurement_bbox_x=box[0], measurement_bbox_y=box[1],
                    measurement_bbox_w=box[2], measurement_bbox_h=box[3],
                    refinement_status=candidate.get("refinement_status", "disabled") if candidate else "no_measurement")

    def draw_trajectory(self, frame):
        if not self.trajectory_checkbox.isChecked() or len(self.trajectory_points) < 2:
            return

        segments = self.trajectory_segments(300)
        for points in segments:
            for start, end in zip(points, points[1:]):
                cv2.line(frame, start, end, (255, 180, 0), 2, cv2.LINE_AA)

        if segments and self.trajectory_points[-1] is not None:
            cv2.circle(frame, segments[-1][-1], 5, (255, 255, 255), 1, cv2.LINE_AA)

    def trajectory_segments(self, limit=600):
        segments, current = [], []
        for point in self.trajectory_points[-limit:]:
            if point is None:
                if current:
                    segments.append(self.smoothed_points(current))
                    current = []
            else:
                current.append(point)
        if current:
            segments.append(self.smoothed_points(current))
        return segments

    def smoothed_points(self, points):
        window = max(1, int(getattr(self.args, "map_smoothing", 1)))
        if window <= 1 or len(points) < 3:
            return points

        if window % 2 == 0:
            window += 1

        radius = window // 2
        smoothed = []
        for index in range(len(points)):
            start = max(0, index - radius)
            end = min(len(points), index + radius + 1)
            segment = points[start:end]
            x = int(round(sum(point[0] for point in segment) / len(segment)))
            y = int(round(sum(point[1] for point in segment) / len(segment)))
            smoothed.append((x, y))
        return smoothed

    def scaled_map_rect(self, available_rect, roi):
        available_x1, available_y1, available_x2, available_y2 = available_rect
        available_width = max(1, available_x2 - available_x1)
        available_height = max(1, available_y2 - available_y1)
        roi_x1, roi_y1, roi_x2, roi_y2 = roi
        roi_width = max(1, roi_x2 - roi_x1)
        roi_height = max(1, roi_y2 - roi_y1)
        scale = min(available_width / roi_width, available_height / roi_height)
        map_width = max(1, int(roi_width * scale))
        map_height = max(1, int(roi_height * scale))
        x1 = available_x1 + (available_width - map_width) // 2
        y1 = available_y1 + (available_height - map_height) // 2
        return x1, y1, x1 + map_width, y1 + map_height

    def map_point_from_video_point(self, point, roi, map_rect):
        px, py = point
        roi_x1, roi_y1, roi_x2, roi_y2 = roi
        map_x1, map_y1, map_x2, map_y2 = map_rect
        roi_width = max(1, roi_x2 - roi_x1)
        roi_height = max(1, roi_y2 - roi_y1)
        map_width = max(1, map_x2 - map_x1)
        map_height = max(1, map_y2 - map_y1)

        x = map_x1 + int((px - roi_x1) * map_width / roi_width)
        y = map_y1 + int((py - roi_y1) * map_height / roi_height)
        x = max(map_x1, min(map_x2, x))
        y = max(map_y1, min(map_y2, y))
        return x, y

    def build_map_frame(self, width, height):
        if self.calibration is not None:
            status = self.latest_measurement_status
            if self.trajectory_points and self.trajectory_points[-1] is not None and self.calibration.project(self.trajectory_points[-1]) is None:
                status += " / ausserhalb Referenzflaeche"
            return render_ground_map(self.calibration, self.trajectory_points[-600:], width, height,
                                     status, self.args.map_smoothing)
        frame = numpy.full((height, width, 3), (245, 245, 245), dtype=numpy.uint8)
        margin = self.map_margin
        available_rect = (margin, margin + 8, width - margin, height - margin)
        roi = self.classic_processor.roi_rect(self.args.display_width, self.args.display_height)
        map_rect = self.scaled_map_rect(available_rect, roi)
        x1, y1, x2, y2 = map_rect

        ax1, ay1, ax2, ay2 = available_rect
        cv2.rectangle(frame, (ax1, ay1), (ax2, ay2), (225, 225, 225), 1)
        cv2.rectangle(frame, (x1, y1), (x2, y2), (70, 70, 70), 1)
        origin = (x2, y2)
        cv2.circle(frame, origin, 4, (40, 40, 40), -1, cv2.LINE_AA)
        cv2.arrowedLine(frame, origin, (max(x1, x2 - 34), y2), (90, 90, 90), 1, cv2.LINE_AA, tipLength=0.25)
        cv2.arrowedLine(frame, origin, (x2, max(y1, y2 - 34)), (90, 90, 90), 1, cv2.LINE_AA, tipLength=0.25)
        cv2.putText(
            frame,
            "(0,0)",
            (max(x1, x2 - 52), max(y1 + 14, y2 - 8)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            (40, 40, 40),
            1,
            cv2.LINE_AA,
        )

        for fraction in (0.25, 0.5, 0.75):
            gx = x1 + int((x2 - x1) * fraction)
            gy = y1 + int((y2 - y1) * fraction)
            cv2.line(frame, (gx, y1), (gx, y2), (215, 215, 215), 1)
            cv2.line(frame, (x1, gy), (x2, gy), (215, 215, 215), 1)

        mapped_segments = [[self.map_point_from_video_point(point, roi, map_rect) for point in segment]
                           for segment in self.trajectory_segments()]
        for mapped_points in mapped_segments:
            if len(mapped_points) >= 2:
                polyline = numpy.array(mapped_points, dtype=numpy.int32).reshape((-1, 1, 2))
                cv2.polylines(frame, [polyline], False, (0, 145, 255), 2, cv2.LINE_AA)
            cv2.circle(frame, mapped_points[0], 4, (70, 130, 70), -1, cv2.LINE_AA)

        if mapped_segments and self.trajectory_points[-1] is not None:
            current_point = mapped_segments[-1][-1]
            cv2.line(frame, origin, current_point, (0, 190, 255), 2, cv2.LINE_AA)
            cv2.circle(frame, current_point, 5, (0, 0, 220), -1, cv2.LINE_AA)
            cv2.circle(frame, current_point, 7, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.circle(frame, origin, 4, (40, 40, 40), -1, cv2.LINE_AA)

        point_count = sum(len(segment) for segment in mapped_segments)
        status = f"Loop {self.classic_loop_index}  Punkte {point_count}  {self.latest_measurement_status}"
        cv2.putText(
            frame,
            status,
            (margin, 17),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (40, 40, 40),
            1,
            cv2.LINE_AA,
        )
        return frame

    def update_map_view(self):
        if not hasattr(self, "map_label"):
            return

        width = max(260, self.map_label.width())
        height = max(120, self.map_label.height())
        map_frame = self.build_map_frame(width, height)
        rgb_frame = cv2.cvtColor(map_frame, cv2.COLOR_BGR2RGB)
        q_image = QImage(
            rgb_frame.data,
            width,
            height,
            rgb_frame.shape[2] * width,
            QImage.Format_RGB888,
        ).copy()
        self.map_label.setPixmap(QPixmap.fromImage(q_image))

    def save_classic_measurements(self):
        if not self.classic_measurements:
            self.add_log("Keine Messpunkte zum Speichern.")
            return

        default_name = BASE_DIR / f"messpunkte_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        file_name, _ = QFileDialog.getSaveFileName(
            self,
            "Messpunkte speichern",
            str(default_name),
            "CSV-Dateien (*.csv);;Alle Dateien (*.*)",
        )
        if not file_name:
            return

        fieldnames = list(self.classic_measurements[0].keys())
        with Path(file_name).open("w", newline="", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(self.classic_measurements)
        self.save_calibration_sidecar(file_name)

        self.add_log(f"Messpunkte gespeichert: {file_name}")

    def clear_classic_measurements(self):
        self.classic_measurements.clear()
        self.classic_frame_records.clear()
        self.trajectory_points.clear()
        self.classic_measurement_index = 0
        self.classic_loop_index = 0
        self.start_measurement_segment()
        self.add_log("Messpunkte und Trajektorie geloescht.")

    def save_frame_records(self):
        if not self.classic_frame_records:
            self.add_log("Keine Frames zum Speichern.")
            return
        file_name, _ = QFileDialog.getSaveFileName(self, "Frameprotokoll speichern",
            str(BASE_DIR / f"frames_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"), "CSV-Dateien (*.csv)")
        if not file_name:
            return
        with Path(file_name).open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=list(self.classic_frame_records[0]))
            writer.writeheader()
            writer.writerows(self.classic_frame_records)
        self.save_calibration_sidecar(file_name)
        self.add_log(f"Frameprotokoll gespeichert: {file_name}")

    def save_calibration_sidecar(self, filename):
        if self.calibration_registry:
            Path(filename).with_suffix(".calibrations.json").write_text(
                json.dumps(self.calibration_registry, indent=2) + "\n", encoding="utf-8")

    def log_classic_diagnostics(self, diagnostics):
        candidate = diagnostics.get("candidate")
        now = time.monotonic()

        if candidate is None:
            if not self.classic_no_candidate_logged and self.current_status != STATUS[0]:
                self.add_log("Klassisch aktiv: im ROI wurde noch kein Boot-Kandidat gefunden.")
                self.classic_no_candidate_logged = True
            return

        x, y, width, height = candidate["bbox"]
        mx, my = candidate["measurement_point"]
        area = candidate["area"]
        _roi_x1, _roi_y1, roi_x2, roi_y2 = diagnostics.get(
            "roi",
            (0, 0, self.args.display_width, self.args.display_height),
        )
        roi_mx = roi_x2 - mx
        roi_my = roi_y2 - my
        if now - self.classic_log_time < self.args.classic_log_interval:
            return

        self.add_log(
            f"Klassisch: {self.args.classic_label} x={x}, y={y}, w={width}, h={height}, "
            f"Flaeche={area:.0f}, Messpunkt=({mx},{my}), ROI_BR=({roi_mx},{roi_my})"
        )
        self.classic_last_log_key = (x, y, width, height)
        self.classic_log_time = now
        self.classic_no_candidate_logged = False

    def activate_manual_selection(self):
        if self.current_status == STATUS[0]:
            self.add_log("Manuelles Tracking: erst Verbinden klicken.")
            return

        self.resume_after_manual_selection = not self.is_paused
        self.set_paused(True, log_message=False)
        self.manual_selection_active = True
        self.video_view.viewport().setCursor(Qt.CrossCursor)
        self.add_log(
            f"Video pausiert. Rechteck ueber '{self.manual_tracker_label}' ziehen."
        )

    def eventFilter(self, watched, event):
        if watched is self.video_view.viewport() and self.manual_selection_active:
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self.manual_dragging = True
                self.manual_selection_origin = event.position().toPoint()
                self.rubber_band.setGeometry(QRect(self.manual_selection_origin, self.manual_selection_origin))
                self.rubber_band.show()
                return True

            if event.type() == QEvent.MouseMove and self.manual_dragging:
                self.rubber_band.setGeometry(
                    QRect(self.manual_selection_origin, event.position().toPoint()).normalized()
                )
                return True

            if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton and self.manual_dragging:
                self.rubber_band.hide()
                viewport_rect = QRect(self.manual_selection_origin, event.position().toPoint()).normalized()
                self.manual_selection_active = False
                self.manual_dragging = False
                self.video_view.viewport().unsetCursor()
                self.manual_selection_origin = QPoint()
                tracking_started = self.start_manual_tracking_from_viewport_rect(viewport_rect)
                if self.resume_after_manual_selection:
                    self.set_paused(False, log_message=False)
                    if tracking_started:
                        self.add_log("Video fortgesetzt. Tracking laeuft.")
                    else:
                        self.add_log("Video fortgesetzt. Tracking wurde nicht gestartet.")
                self.resume_after_manual_selection = False
                return True

        return super().eventFilter(watched, event)

    def viewport_rect_to_canvas_bbox(self, viewport_rect):
        top_left = self.video_view.mapToScene(viewport_rect.topLeft())
        bottom_right = self.video_view.mapToScene(viewport_rect.bottomRight())
        x1 = max(0, min(self.args.display_width - 1, int(top_left.x())))
        y1 = max(0, min(self.args.display_height - 1, int(top_left.y())))
        x2 = max(0, min(self.args.display_width - 1, int(bottom_right.x())))
        y2 = max(0, min(self.args.display_height - 1, int(bottom_right.y())))
        x1, x2 = sorted((x1, x2))
        y1, y2 = sorted((y1, y2))
        return x1, y1, x2, y2

    def start_manual_tracking_from_viewport_rect(self, viewport_rect):
        if self.current_canvas_frame is None:
            self.add_log("Manuelles Tracking nicht gestartet: noch kein Videoframe vorhanden.")
            return False

        x1, y1, x2, y2 = self.viewport_rect_to_canvas_bbox(viewport_rect)
        width = x2 - x1
        height = y2 - y1
        if width < 8 or height < 8:
            self.add_log("Manuelles Tracking nicht gestartet: Rechteck ist zu klein.")
            return False

        try:
            tracker = TemplateTracker(self.current_canvas_frame, (x1, y1, width, height))
        except ValueError as exc:
            self.add_log(f"Manuelles Tracking konnte nicht initialisiert werden: {exc}")
            return False

        self.manual_tracker = tracker
        self.manual_tracker_log_time = 0.0
        self.manual_track_frame_index = 0
        self.add_log(
            f"Manuelles Tracking gestartet: {self.manual_tracker_label} "
            f"x={x1}, y={y1}, w={width}, h={height}"
        )
        return True

    def clear_manual_tracking(self, reason="Manuelles Tracking geloescht."):
        had_tracker = self.manual_tracker is not None
        self.manual_tracker = None
        self.manual_track_frame_index = 0
        self.manual_selection_active = False
        self.manual_dragging = False
        self.rubber_band.hide()
        self.video_view.viewport().unsetCursor()
        if had_tracker:
            self.add_log(reason)

    def update_manual_tracking(self, raw_frame, display_frame=None):
        if self.manual_tracker is None:
            return raw_frame if display_frame is None else display_frame

        if display_frame is None:
            display_frame = raw_frame

        track_every = max(1, self.args.manual_track_every)
        if self.manual_track_frame_index % track_every == 0:
            ok, bbox, score = self.manual_tracker.update(raw_frame)
            if not ok:
                self.add_log(f"Manuelles Tracking verloren: {self.manual_tracker_label} score={score:.2f}")
                self.manual_tracker = None
                return display_frame
        else:
            bbox = self.manual_tracker.bbox
            score = self.manual_tracker.score

        self.manual_track_frame_index += 1

        x, y, width, height = [int(value) for value in bbox]
        x1 = max(0, x)
        y1 = max(0, y)
        x2 = min(display_frame.shape[1] - 1, x + width)
        y2 = min(display_frame.shape[0] - 1, y + height)
        label = f"{self.manual_tracker_label} tracking {score:.2f}"

        cv2.rectangle(display_frame, (x1, y1), (x2, y2), (0, 180, 255), 2)
        cv2.putText(
            display_frame,
            label,
            (x1 + 4, max(18, y1 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (0, 180, 255),
            2,
            cv2.LINE_AA,
        )

        now = time.monotonic()
        if now - self.manual_tracker_log_time > 2.0:
            self.add_log(f"Tracking aktiv: {self.manual_tracker_label} score={score:.2f}")
            self.manual_tracker_log_time = now

        return display_frame

    def toggle_video(self):
        if self.current_status == STATUS[0]:
            self.start_video()
        else:
            self.stop_video()

    def start_video(self):
        if not self.args.video_file:
            self.select_video_file()
            if not self.args.video_file:
                return
        if self.calibration is not None:
            try:
                self.calibration.validate_context(video_digest(self.args.video_file), [self.args.display_width, self.args.display_height])
            except (OSError, ValueError) as exc:
                self.clear_calibration()
                self.add_log(f"Kalibrierung deaktiviert: {exc}")
        self.start_measurement_segment()
        self.update_status(STATUS[2])
        self.is_paused = False
        self.pause_button.setText("Pause")
        self.pause_button.setEnabled(False)
        self.connect_button.setDisabled(True)
        self.classic_last_log_key = None
        self.classic_no_candidate_logged = False
        if self.args.use_classic:
            self.add_log(
                "Klassische Pipeline aktiv fuer dieses Bootvideo: ROI -> Grau -> Gauss -> Maske -> Morphologie -> Konturen."
            )

        self.worker = VideoFileWorker(self.args)
        self.thread = QThread()
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.frameReady.connect(self.update_frame)
        self.worker.statusChanged.connect(self.update_status)
        self.worker.logAdded.connect(self.add_log)
        self.worker.loopRestarted.connect(self.on_loop_restarted)
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.finished.connect(self.on_thread_finished)
        self.thread.start()

    def stop_video(self):
        self.connect_button.setDisabled(True)
        self.pause_button.setEnabled(False)
        self.is_paused = False
        if self.worker is not None:
            self.worker.stop()

    def on_thread_finished(self):
        self.worker = None
        self.thread = None
        self.connect_button.setDisabled(False)
        self.pause_button.setEnabled(False)
        self.pause_button.setText("Pause")
        self.is_paused = False
        self.clear_manual_tracking("Manuelles Tracking beim Stop geloescht.")
        self.update_status(STATUS[0])

    def on_loop_restarted(self):
        self.clear_manual_tracking("Manuelles Tracking geloescht: Video startet von vorne.")
        self.classic_loop_index += 1
        self.start_measurement_segment()
        self.add_log(f"Trajektorie neu gestartet: Loop {self.classic_loop_index}.")

    def toggle_pause(self):
        if self.current_status not in {STATUS[1], STATUS[4]}:
            self.add_log("Pause ist erst nach Verbinden moeglich.")
            return
        self.set_paused(not self.is_paused)

    def set_paused(self, paused, log_message=True):
        if self.worker is None:
            return

        self.is_paused = paused
        self.worker.set_paused(paused)
        self.pause_button.setText("Fortsetzen" if paused else "Pause")
        self.update_status(STATUS[4] if paused else STATUS[1])
        if log_message:
            self.add_log("Video pausiert." if paused else "Video fortgesetzt.")

    def update_status(self, text):
        color = STATUS_COLOR.get(text, "gray")
        self.status_value_label.setText(text)
        self.status_value_label.setStyleSheet(f"color:{color}")
        self.status_display.setText(text)
        self.status_display.setStyleSheet(f"color:{color}; font-weight: bold;")
        self.current_status = text

        if text == STATUS[1]:
            self.connect_button.setText("Trennen")
            self.connect_button.setStyleSheet(f"background-color:{STATUS_COLOR[STATUS[3]]}")
            self.connect_button.setDisabled(False)
            self.pause_button.setEnabled(True)
        elif text == STATUS[0]:
            self.connect_button.setText("Verbinden")
            self.connect_button.setStyleSheet(f"background-color:{STATUS_COLOR[STATUS[1]]}")
            self.pause_button.setEnabled(False)
        elif text == STATUS[4]:
            self.connect_button.setText("Trennen")
            self.connect_button.setStyleSheet(f"background-color:{STATUS_COLOR[STATUS[3]]}")
            self.connect_button.setDisabled(False)
            self.pause_button.setEnabled(True)

    def start_recording(self):
        self.is_recording_requested = True
        self.add_log("Aufnahme angefordert.")

    def stop_recording(self):
        self.is_recording_requested = False
        self.add_log("Aufnahme stoppen angefordert.")

    def update_frame(self, frame, frame_index=None, video_time=None):
        self.current_frame_index = frame_index
        self.current_video_time = video_time
        raw_frame = fit_frame_to_canvas(frame, self.args.display_width, self.args.display_height)
        raw_frame = numpy.ascontiguousarray(raw_frame)
        self.current_canvas_frame = raw_frame.copy()
        display_frame = raw_frame.copy()

        if self.args.use_classic:
            display_frame = self.apply_classic_processing(display_frame)

        display_frame = self.update_manual_tracking(raw_frame, display_frame)

        if self.is_recording_requested and not self.was_recording_requested:
            self.out = cv2.VideoWriter(
                str(BASE_DIR / "Output.avi"),
                self.fourcc,
                20.0,
                (self.args.display_width, self.args.display_height),
            )
            self.is_recording = True
            self.add_log("Aufnahme gestartet.")
        elif not self.is_recording_requested and self.was_recording_requested:
            self.release_recording()
            self.add_log("Aufnahme gestoppt.")

        if self.is_recording and self.out is not None:
            self.out.write(display_frame)

        self.was_recording_requested = self.is_recording_requested

        rgb_frame = cv2.cvtColor(display_frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb_frame.shape
        q_image = QImage(
            rgb_frame.data,
            w,
            h,
            ch * w,
            QImage.Format_RGB888,
        ).copy()
        self.pixmap_item.setPixmap(QPixmap.fromImage(q_image))

    def release_recording(self):
        self.is_recording = False
        if self.out is not None:
            self.out.release()
            self.out = None

    def shutdown(self):
        self.release_recording()
        if self.worker is not None:
            self.worker.stop()
        if self.thread is not None and self.thread.isRunning():
            self.thread.wait(2000)

    def closeEvent(self, event):
        self.shutdown()
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_map_view()


def main():
    app = QApplication(sys.argv)
    widget = VideoSandboxWidget(parse_args())
    app.aboutToQuit.connect(widget.shutdown)

    interrupt_state = {"received": False}

    def request_quit(_signum, _frame):
        if interrupt_state["received"]:
            os._exit(130)
        interrupt_state["received"] = True
        widget.add_log("Ctrl+C empfangen. App wird beendet.")
        QTimer.singleShot(0, widget.close)

    signal.signal(signal.SIGINT, request_quit)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, request_quit)

    signal_timer = QTimer()
    signal_timer.timeout.connect(lambda: None)
    signal_timer.start(200)

    widget.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
