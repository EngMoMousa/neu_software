"""Validated homography for a fixed camera and a single reference plane."""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np


def video_digest(path):
    digest = hashlib.sha256()
    with Path(path).expanduser().open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _points(value, name, minimum):
    try:
        array = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name}: numerische Punktpaare erforderlich.") from exc
    if array.ndim != 2 or array.shape[1] != 4 or not minimum <= len(array) <= 50 or not np.isfinite(array).all():
        raise ValueError(f"{name}: {minimum} bis 50 Zeilen mit Bild-x, Bild-y, Boden-X, Boden-Y erforderlich.")
    if np.any(np.abs(array) > 1e9):
        raise ValueError(f"{name}: lokale Koordinaten sind numerisch zu gross.")
    return array


def _normalized(points):
    centered = points - points.mean(axis=0)
    scale = np.sqrt(np.mean(np.sum(centered ** 2, axis=1)))
    if scale < 1e-10:
        raise ValueError("Referenzpunkte fallen zusammen.")
    return centered / scale


def _check_geometry(image, ground):
    source, target = _normalized(image), _normalized(ground)
    for points in (source, target):
        if np.linalg.svd(points, compute_uv=False)[-1] < 1e-5:
            raise ValueError("Referenzpunkte sind kollinear oder zu eng verteilt.")
        if any(np.linalg.norm(points[i] - points[j]) < 1e-7 for i in range(len(points)) for j in range(i)):
            raise ValueError("Doppelte Referenzpunkte sind nicht zulaessig.")
    equations = []
    for (x, y), (u, v) in zip(source, target):
        equations.extend(([-x, -y, -1, 0, 0, 0, u*x, u*y, u],
                          [0, 0, 0, -x, -y, -1, v*x, v*y, v]))
    if np.linalg.matrix_rank(np.asarray(equations), tol=1e-8) < 8:
        raise ValueError("Referenzanordnung bestimmt keine eindeutige Homographie.")


class PlanarCalibration:
    def __init__(self, data):
        if not isinstance(data, dict) or data.get("schema_version") != 1:
            raise ValueError("Unbekanntes Kalibrierungsformat.")
        if data.get("camera_fixed") is not True:
            raise ValueError("Eine feste Kamera und eine feste Referenzebene muessen bestaetigt sein.")
        kind = data.get("reference_kind")
        if kind not in ("measured", "synthetic"):
            raise ValueError("Referenzart muss measured oder synthetic sein.")
        size = data.get("canvas_size")
        if (not isinstance(size, list) or len(size) != 2
                or any(type(value) is not int or value <= 1 for value in size)):
            raise ValueError("Canvasgroesse muss zwei positive ganze Pixelzahlen enthalten.")
        digest = data.get("video_sha256", "")
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("Eine gueltige SHA-256-Pruefsumme der Videoquelle fehlt.")
        frame_index = data.get("reference_frame_index")
        if type(frame_index) is not int or frame_index < 0:
            raise ValueError("Der Referenzframe muss ein nichtnegativer Quellframeindex sein.")
        tolerance = data.get("max_error_m", .05)
        if type(tolerance) not in (int, float) or not np.isfinite(tolerance) or not 0 < tolerance <= 1000:
            raise ValueError("Die maximale Abweichung muss positiv und endlich sein (Meter).")
        self.references = _points(data.get("reference_points"), "Referenzpunkte", 4)
        self.controls = _points(data.get("control_points"), "Unabhaengige Kontrollpunkte", 1)
        all_image_points = np.vstack((self.references[:, :2], self.controls[:, :2]))
        if np.any(all_image_points < 0) or np.any(all_image_points >= np.asarray(size)):
            raise ValueError("Bildpunkte muessen innerhalb des gespeicherten Canvas liegen.")
        _check_geometry(self.references[:, :2], self.references[:, 2:])
        self.image_hull = cv2.convexHull(self.references[:, :2].astype(np.float32))
        for point in self.controls[:, :2]:
            if np.any(np.linalg.norm(self.references[:, :2] - point, axis=1) < 1e-5):
                raise ValueError("Kontrollpunkte duerfen keine zur Anpassung verwendeten Referenzpunkte sein.")
            if not self.contains(point):
                raise ValueError("Kontrollpunkte muessen innerhalb der Referenzflaeche liegen.")
        matrix, _ = cv2.findHomography(self.references[:, :2], self.references[:, 2:], method=0)
        if matrix is None or not np.isfinite(matrix).all() or np.linalg.cond(matrix) > 1e12:
            raise ValueError("Die Transformation ist singulaer oder numerisch instabil.")
        self.matrix = matrix / np.linalg.norm(matrix)
        denominators = np.column_stack((self.image_hull[:, 0], np.ones(len(self.image_hull)))) @ self.matrix[2]
        if np.any(np.abs(denominators) < 1e-10) or not (np.all(denominators > 0) or np.all(denominators < 0)):
            raise ValueError("Die Transformation hat einen Horizont innerhalb der Referenzflaeche.")
        self.fit_errors = self._errors(self.references)
        self.control_errors = self._errors(self.controls)
        if max(self.fit_errors.max(), self.control_errors.max()) > tolerance:
            raise ValueError(f"Referenz-/Kontrollfehler ueber {tolerance:g} m "
                             f"(Kontrollmaximum {self.control_errors.max():.4f} m).")
        self.data = {
            "schema_version": 1, "camera_fixed": True, "reference_kind": kind,
            "canvas_size": list(size), "video_sha256": digest, "reference_frame_index": frame_index,
            "max_error_m": float(tolerance), "reference_points": self.references.tolist(),
            "control_points": self.controls.tolist(),
        }
        self.calibration_id = hashlib.sha256(json.dumps(self.data, sort_keys=True).encode()).hexdigest()[:20]
        self.unit = "synthetic_m" if kind == "synthetic" else "m"

    def contains(self, point):
        return cv2.pointPolygonTest(self.image_hull, (float(point[0]), float(point[1])), False) >= 0

    def _transform(self, points):
        homogeneous = np.column_stack((points, np.ones(len(points)))) @ self.matrix.T
        if np.any(np.abs(homogeneous[:, 2]) < 1e-10):
            raise ValueError("Bildpunkt liegt am Horizont der Transformation.")
        return homogeneous[:, :2] / homogeneous[:, 2:]

    def _errors(self, pairs):
        return np.linalg.norm(self._transform(pairs[:, :2]) - pairs[:, 2:], axis=1)

    def project(self, point):
        point = np.asarray(point, dtype=float)
        if point.shape != (2,) or not np.isfinite(point).all() or not self.contains(point):
            return None
        return tuple(self._transform(point.reshape(1, 2))[0])

    def validate_context(self, digest, canvas_size):
        if digest != self.data["video_sha256"]:
            raise ValueError("Die Kalibrierung gehoert zu einer anderen Videodatei.")
        if list(canvas_size) != self.data["canvas_size"]:
            raise ValueError("Die Kalibrierung gehoert zu einer anderen Canvasgroesse.")

    def to_dict(self):
        return dict(self.data, calibration_id=self.calibration_id, homography=self.matrix.tolist(),
                    fit_error_max_m=float(self.fit_errors.max()),
                    control_error_max_m=float(self.control_errors.max()))

    @classmethod
    def load(cls, path):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def save(self, path):
        Path(path).write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")
