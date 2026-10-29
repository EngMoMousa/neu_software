"""Small planar mosaic with inspectable registration; coordinates are map pixels, never GPS."""

from dataclasses import asdict, dataclass
import math

import cv2
import numpy as np


class StitchingError(ValueError):
    def __init__(self, reason, details=None):
        super().__init__(reason)
        self.details = dict(details or {}, reason=reason)


@dataclass(frozen=True)
class StitchingConfig:
    feature_limit: int = 4000
    ratio: float = .75
    ransac_threshold: float = 3.
    min_matches: int = 24
    min_inliers: int = 16
    min_inlier_ratio: float = .45
    min_spread: float = .04
    min_overlap: float = .25
    max_canvas_pixels: int = 12_000_000
    max_canvas_side: int = 8192
    seed: int = 20261029

    def __post_init__(self):
        integers = (self.feature_limit, self.min_matches, self.min_inliers, self.max_canvas_pixels, self.max_canvas_side, self.seed)
        if any(isinstance(x, bool) or not isinstance(x, int) or x < 1 for x in integers):
            raise ValueError("Stitching-Grenzen muessen positive ganze Zahlen sein.")
        if self.min_matches < self.min_inliers or self.min_inliers < 4:
            raise ValueError("Zu wenige Merkmalszuordnungen fuer eine Homographie.")
        if any(not math.isfinite(x) or not 0 < x < 1 for x in (self.ratio, self.min_inlier_ratio, self.min_spread, self.min_overlap)):
            raise ValueError("Ungueltige Stitching-Anteile.")
        if not math.isfinite(self.ransac_threshold) or self.ransac_threshold <= 0:
            raise ValueError("RANSAC-Grenze muss positiv sein.")


@dataclass
class Registration:
    homography: np.ndarray
    source_points: np.ndarray
    target_points: np.ndarray
    fit_mask: np.ndarray
    inlier_mask: np.ndarray
    diagnostics: dict


@dataclass
class Mosaic:
    image: np.ndarray
    coverage: np.ndarray
    transforms: list
    anchor_to_map: np.ndarray
    registrations: list
    summary: dict


def validate_image(image):
    if (not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.ndim != 3
            or image.shape[2] != 3 or min(image.shape[:2]) < 16):
        raise StitchingError("Ein ausreichend grosses BGR8-Bild wird benoetigt.")


def project_points(matrix, points):
    matrix, points = np.asarray(matrix, dtype=np.float64), np.asarray(points, dtype=np.float64)
    if matrix.shape != (3, 3) or points.ndim != 2 or points.shape[1] != 2 or not np.isfinite(matrix).all() or not np.isfinite(points).all():
        raise StitchingError("Ungueltige Transformation oder Bildpunkte.")
    homogeneous = np.column_stack((points, np.ones(len(points)))) @ matrix.T
    if np.any(np.abs(homogeneous[:, 2]) < 1e-8):
        raise StitchingError("Bildpunkte liegen am projektiven Horizont.")
    result = homogeneous[:, :2]/homogeneous[:, 2:3]
    if not np.isfinite(result).all():
        raise StitchingError("Transformation liefert keine endlichen Bildpunkte.")
    return result


def corners(shape):
    height, width = shape[:2]
    return np.array([[0, 0], [width-1, 0], [width-1, height-1], [0, height-1]], np.float64)


def projected_corners(matrix, shape):
    matrix = np.asarray(matrix, np.float64)
    if matrix.shape != (3, 3) or not np.isfinite(matrix).all() or abs(np.linalg.det(matrix)) < 1e-10:
        raise StitchingError("Homographie ist ungueltig oder entartet.")
    source = corners(shape)
    denominators = np.column_stack((source, np.ones(4))) @ matrix[2]
    if not (np.all(denominators > 1e-8) or np.all(denominators < -1e-8)):
        raise StitchingError("Projektiver Horizont schneidet das Bild.")
    polygon = project_points(matrix, source).astype(np.float32)
    if not cv2.isContourConvex(polygon) or cv2.contourArea(polygon, oriented=True) <= 0:
        raise StitchingError("Homographie klappt oder spiegelt das Bild.")
    return polygon


def check_pair_geometry(matrix, source_shape, target_shape, config):
    polygon = projected_corners(matrix, source_shape)
    target = corners(target_shape).astype(np.float32)
    area, original = cv2.contourArea(polygon), cv2.contourArea(corners(source_shape).astype(np.float32))
    area_ratio = area/original
    if not .25 <= area_ratio <= 4:
        raise StitchingError("Zu grosse Groessenveraenderung zwischen den Aufnahmen.", dict(area_ratio=area_ratio))
    intersection, _ = cv2.intersectConvexConvex(polygon, target)
    overlap = float(intersection)/min(area, cv2.contourArea(target))
    if overlap < config.min_overlap:
        raise StitchingError("Zu wenig geometrische Ueberlappung.", dict(overlap_fraction=overlap))
    return dict(area_ratio=area_ratio, overlap_fraction=overlap)


def detect_features(image, config):
    validate_image(image)
    return cv2.SIFT_create(nfeatures=config.feature_limit).detectAndCompute(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), None)


def estimate_pair(source, target, config=None, source_features=None, target_features=None, seed_offset=0):
    """Estimate source -> preceding target. Every fifth match is held out before fitting."""
    config = config or StitchingConfig()
    validate_image(source)
    validate_image(target)
    sk, sd = source_features or detect_features(source, config)
    tk, td = target_features or detect_features(target, config)
    stats = dict(source_features=len(sk), target_features=len(tk))
    if sd is None or td is None or min(len(sk), len(tk)) < config.min_matches:
        raise StitchingError("Zu wenige Bildmerkmale fuer eine verlaessliche Zuordnung.", stats)
    matcher = cv2.BFMatcher(cv2.NORM_L2)
    forward, reverse = matcher.knnMatch(sd, td, k=2), matcher.knnMatch(td, sd, k=2)
    reciprocal = {pair[0].queryIdx: pair[0].trainIdx for pair in reverse if len(pair) == 2 and pair[0].distance < config.ratio*pair[1].distance}
    good = [pair[0] for pair in forward if len(pair) == 2 and pair[0].distance < config.ratio*pair[1].distance
            and reciprocal.get(pair[0].trainIdx) == pair[0].queryIdx]
    stats["mutual_ratio_matches"] = len(good)
    if len(good) < config.min_matches:
        raise StitchingError("Zu wenige beidseitig bestaetigte Merkmalszuordnungen.", stats)
    source_points = np.float32([sk[m.queryIdx].pt for m in good])
    target_points = np.float32([tk[m.trainIdx].pt for m in good])
    fit = np.ones(len(good), bool)
    held_out = np.random.default_rng(config.seed+seed_offset).permutation(len(good))[:max(4, len(good)//5)]
    fit[held_out] = False
    cv2.setRNGSeed((config.seed+seed_offset) % (2**31-1))
    matrix, mask = cv2.findHomography(source_points[fit], target_points[fit], cv2.RANSAC,
        config.ransac_threshold, maxIters=3000, confidence=.995)
    if matrix is None or mask is None:
        raise StitchingError("Keine stabile Homographie gefunden.", stats)
    inliers = np.zeros(len(good), bool)
    inliers[fit] = mask.ravel().astype(bool)
    stats.update(fit_matches=int(fit.sum()), inliers=int(inliers.sum()), inlier_ratio=float(inliers.sum()/fit.sum()),
                 held_out_matches=int((~fit).sum()))
    if inliers.sum() < config.min_inliers or stats["inlier_ratio"] < config.min_inlier_ratio:
        raise StitchingError("Zu wenige konsistente Zuordnungen fuer die Karte.", stats)
    source_spread = cv2.contourArea(cv2.convexHull(source_points[inliers]))/(source.shape[0]*source.shape[1])
    target_spread = cv2.contourArea(cv2.convexHull(target_points[inliers]))/(target.shape[0]*target.shape[1])
    stats.update(source_inlier_spread=float(source_spread), target_inlier_spread=float(target_spread))
    if min(source_spread, target_spread) < config.min_spread:
        raise StitchingError("Merkmale liegen nur in einem kleinen Bildbereich; keine tragfaehige Bodenregistrierung.", stats)
    stats.update(check_pair_geometry(matrix, source.shape, target.shape, config))
    errors = np.linalg.norm(project_points(matrix, source_points)-target_points, axis=1)
    stats.update(inlier_median_error_px=float(np.median(errors[inliers])),
        inlier_p95_error_px=float(np.percentile(errors[inliers], 95)),
        held_out_median_error_px=float(np.median(errors[~fit])),
        held_out_fraction_within_threshold=float(np.mean(errors[~fit] <= config.ransac_threshold)))
    if stats["held_out_fraction_within_threshold"] < .5:
        raise StitchingError("Zurueckgehaltene Merkmalszuordnungen bestaetigen die Ausrichtung nicht.", stats)
    return Registration(matrix/matrix[2, 2], source_points, target_points, fit, inliers, stats)


def compose(images, anchor_transforms, config=None):
    config = config or StitchingConfig()
    if not images or len(images) != len(anchor_transforms) or len(images) > 30:
        raise StitchingError("Bilder und Transformationen passen nicht zusammen (maximal 30 Aufnahmen).")
    polygons = []
    for image, matrix in zip(images, anchor_transforms):
        validate_image(image)
        polygons.append(projected_corners(matrix, image.shape))
    all_points = np.vstack(polygons)
    low, high = np.floor(all_points.min(axis=0)), np.ceil(all_points.max(axis=0))+1
    width, height = (high-low).astype(np.int64)
    if min(width, height) < 1 or max(width, height) > config.max_canvas_side or int(width)*int(height) > config.max_canvas_pixels:
        raise StitchingError("Kartenflaeche ueberschreitet die Arbeitsgrenzen; Registrierung pruefen.", dict(canvas_size=[int(width), int(height)]))
    translation = np.array([[1., 0., -low[0]], [0., 1., -low[1]], [0., 0., 1.]])
    transforms = [translation @ matrix for matrix in anchor_transforms]
    colors = np.zeros((height, width, 3), np.float32)
    weights = np.zeros((height, width), np.float32)
    coverage = np.zeros((height, width), np.uint16)
    for image, matrix in zip(images, transforms):
        h, w = image.shape[:2]
        valid = np.ones((h, w), np.uint8)
        distance = cv2.distanceTransform(np.pad(valid, 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
        distance /= distance.max()
        colors += cv2.warpPerspective(image.astype(np.float32)*distance[:, :, None], matrix, (width, height))
        weights += cv2.warpPerspective(distance, matrix, (width, height))
        coverage += cv2.warpPerspective(valid, matrix, (width, height), flags=cv2.INTER_NEAREST)
    mosaic = np.zeros_like(colors, dtype=np.uint8)
    visible = coverage > 0
    mosaic[visible] = np.clip(colors[visible]/np.maximum(weights[visible, None], 1e-8), 0, 255).astype(np.uint8)
    return Mosaic(mosaic, coverage, transforms, translation, [], dict(
        canvas_size=[int(width), int(height)], covered_pixels=int(visible.sum()),
        multiple_view_pixels=int((coverage > 1).sum()),
        covered_area_relative_to_first=float(visible.sum()/(images[0].shape[0]*images[0].shape[1])),
        coordinate_system="map pixels, upper-left origin, x right, y down; first image orientation; not north-aligned or georeferenced"))


def stitch_images(images, config=None):
    config = config or StitchingConfig()
    if not 2 <= len(images) <= 30:
        raise StitchingError("Zwei bis 30 ueberlappende Aufnahmen erforderlich.")
    features = [detect_features(image, config) for image in images]
    registrations, transforms = [], [np.eye(3)]
    for index in range(1, len(images)):
        try:
            pair = estimate_pair(images[index], images[index-1], config, features[index], features[index-1], index)
        except StitchingError as exc:
            raise StitchingError(str(exc), dict(exc.details, source_image=index, target_image=index-1)) from exc
        registrations.append(pair)
        transforms.append(transforms[-1] @ pair.homography)
    result = compose(images, transforms, config)
    result.registrations = registrations
    result.summary.update(configuration=asdict(config), images=len(images), registration_method="SIFT, mutual Lowe-ratio matches, held-out matches, RANSAC homography, chained planar transforms, distance-weighted blending")
    return result


def draw_registration(source, target, registration):
    h, w = max(source.shape[0], target.shape[0]), source.shape[1]
    canvas = np.zeros((h, w+target.shape[1], 3), np.uint8)
    canvas[:source.shape[0], :w] = source
    canvas[:target.shape[0], w:] = target
    indices = np.flatnonzero(registration.inlier_mask)[::max(1, int(registration.inlier_mask.sum())//80)]
    for index in indices:
        a = tuple(np.round(registration.source_points[index]).astype(int))
        b = tuple(np.round(registration.target_points[index]+[w, 0]).astype(int))
        cv2.line(canvas, a, b, (70, 220, 70), 1, cv2.LINE_AA)
    return canvas
