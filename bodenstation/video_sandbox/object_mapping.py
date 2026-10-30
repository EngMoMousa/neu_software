"""Classical color candidates -> verified map pixels -> conservative static-object hypotheses."""

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re

import cv2
import numpy as np

from run_stitching import digest, verify_existing
from stitching import project_points, projected_corners, validate_image


def number(value, low, high, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("Ungueltiger Parameter: "+name)
    return float(value)


def validate_profile(profile):
    if not isinstance(profile, dict) or type(profile.get("schema_version")) is not int or profile["schema_version"] != 1:
        raise ValueError("Unbekanntes Farbziel-Profil.")
    if profile.get("measurement_point") != "color_contour_centroid":
        raise ValueError("Dieses Verfahren verwendet den Farbflaechen-Schwerpunkt.")
    classes = profile.get("classes")
    if not isinstance(classes, list) or not 1 <= len(classes) <= 8:
        raise ValueError("Ein bis acht Farbklassen erforderlich.")
    ids, intervals = set(), []
    for item in classes:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", item["id"]) or item["id"] in ids:
            raise ValueError("Farbklassen brauchen eindeutige IDs.")
        ids.add(item["id"])
        if not isinstance(item.get("label"), str) or not 1 <= len(item["label"]) <= 80:
            raise ValueError("Klassenbezeichnung fehlt.")
        ranges = item.get("hsv_ranges")
        if not isinstance(ranges, list) or not 1 <= len(ranges) <= 4:
            raise ValueError("HSV-Bereiche fehlen.")
        for pair in ranges:
            if not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(v, list) or len(v) != 3 for v in pair):
                raise ValueError("HSV-Bereich braucht Unter- und Obergrenze.")
            for channel, high in enumerate((179,255,255)):
                for bound in pair:
                    if type(bound[channel]) is not int:
                        raise ValueError("HSV-Grenzen muessen ganze Zahlen sein.")
                    number(bound[channel], 0, high, "HSV")
                if pair[0][channel] > pair[1][channel]:
                    raise ValueError("Ungueltige Reihenfolge im HSV-Bereich.")
            for other_id, other in intervals:
                if other_id != item["id"] and all(max(pair[0][c], other[0][c]) <= min(pair[1][c], other[1][c]) for c in range(3)):
                    raise ValueError("HSV-Bereiche unterschiedlicher Klassen ueberlappen.")
            intervals.append((item["id"], pair))
        minimum = number(item.get("min_area"), 1, 10_000_000, "min_area")
        number(item.get("max_area"), minimum, 10_000_000, "max_area")
        number(item.get("max_aspect"), 1, 20, "max_aspect")
        number(item.get("min_solidity"), 0, 1, "min_solidity")
    options = profile.get("association")
    if not isinstance(options, dict):
        raise ValueError("Zuordnungsparameter fehlen.")
    radius = number(options.get("radius_px"), .1, 1000, "radius_px")
    number(options.get("ambiguity_margin_px"), 0, radius, "ambiguity_margin_px")
    number(options.get("area_ratio"), 1, 100, "area_ratio")
    if type(options.get("min_views")) is not int or not 2 <= options["min_views"] <= 30:
        raise ValueError("Bestaetigung erfordert mindestens zwei unterschiedliche Bilder.")
    return profile


def detect_color_targets(image, profile):
    validate_image(image)
    validate_profile(profile)
    hsv = cv2.cvtColor(cv2.GaussianBlur(image, (3,3), 0), cv2.COLOR_BGR2HSV)
    detections, rejected, masks = [], [], {}
    h, w = image.shape[:2]
    for item in profile["classes"]:
        mask = np.zeros((h,w), np.uint8)
        for low, high in item["hsv_ranges"]:
            mask |= cv2.inRange(hsv, np.array(low, np.uint8), np.array(high, np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3,3)))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5,5)))
        masks[item["id"]] = mask
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            area = float(cv2.contourArea(contour))
            x,y,width,height = cv2.boundingRect(contour)
            reason = None
            if not item["min_area"] <= area <= item["max_area"]:
                reason = "area"
            elif min(x,y) < 2 or x+width > w-2 or y+height > h-2:
                reason = "image_border"
            elif max(width/height, height/width) > item["max_aspect"]:
                reason = "aspect"
            elif area/max(cv2.contourArea(cv2.convexHull(contour)), 1e-9) < item["min_solidity"]:
                reason = "solidity"
            if reason:
                rejected.append(dict(class_id=item["id"], bbox=[x,y,width,height], reason=reason))
                continue
            moments = cv2.moments(contour)
            point = [moments["m10"]/moments["m00"], moments["m01"]/moments["m00"]]
            detections.append(dict(class_id=item["id"], class_label=item["label"], point=point,
                                   bbox=[x,y,width,height], area=area, contour=contour))
    if len(detections) > 500:
        raise ValueError("Zu viele Farbkandidaten fuer einen kontrollierten Kartenlauf.")
    detections.sort(key=lambda d: (d["class_id"], d["point"][0], d["point"][1]))
    return detections, masks, rejected


@dataclass
class MapBundle:
    directory: Path
    image: np.ndarray
    valid_mask: np.ndarray
    frames: list
    summary: dict
    manifest_sha256: str


def load_bundle(directory):
    directory = Path(directory).resolve()
    summary = json.loads((directory/"summary.json").read_text())
    verify_existing(directory, summary["provenance"])
    data = json.loads((directory/"transforms.json").read_text())
    if data.get("schema_version") != 1 or data.get("units") != "map_pixels" or data.get("georeferenced") is not False:
        raise ValueError("Eine unterstuetzte Pixelkarte mit Transformationen wird benoetigt.")
    image = cv2.imread(str(directory/"mosaic.png"))
    mask = cv2.imread(str(directory/"valid_mask.png"), cv2.IMREAD_GRAYSCALE)
    if image is None or mask is None or list(image.shape[1::-1]) != data.get("canvas_size") or mask.shape != image.shape[:2]:
        raise ValueError("Kartenbild, Gueltigkeitsmaske und Geometrie passen nicht zusammen.")
    entries = data.get("frames")
    if not isinstance(entries, list) or len(entries) != summary["images"] or not 2 <= len(entries) <= 30:
        raise ValueError("Bildzuordnungen fehlen.")
    frames, source_indices = [], set()
    for index, meta in enumerate(entries):
        if meta.get("image_id") != index or type(meta.get("source_frame_index")) is not int or meta["source_frame_index"] in source_indices:
            raise ValueError("Quellbilder brauchen eindeutige Indizes.")
        source_indices.add(meta["source_frame_index"])
        frame = cv2.imread(str(directory/f"frame_{index:02d}.png"))
        if frame is None or list(frame.shape[1::-1]) != meta.get("working_size"):
            raise ValueError("Arbeitsbildgroesse passt nicht zur Transformation.")
        if hashlib.sha256(frame.tobytes()).hexdigest() != meta.get("working_bgr_sha256"):
            raise ValueError("Arbeitsbild und dokumentierte Pixelpruefsumme passen nicht zusammen.")
        matrix = np.asarray(meta.get("working_frame_to_map"), np.float64)
        polygon = projected_corners(matrix, frame.shape)
        if np.any(polygon.min(axis=0) < -1) or np.any(polygon.max(axis=0) > np.array(data["canvas_size"])+1):
            raise ValueError("Aufnahmeflaeche liegt ausserhalb der Karte.")
        original = np.asarray(meta.get("source_frame_to_map"), np.float64)
        resize = np.asarray(meta.get("source_to_work"), np.float64)
        inverse = np.asarray(meta.get("map_to_working_frame"), np.float64)
        if original.shape != (3,3) or resize.shape != (3,3) or inverse.shape != (3,3) or not np.allclose(original, matrix@resize) or not np.allclose(inverse@matrix, np.eye(3), atol=1e-6):
            raise ValueError("Originalbild-, Arbeitsbild- und Kartenkoordinaten sind widerspruechlich.")
        frames.append(dict(metadata=meta, image=frame, matrix=matrix))
    return MapBundle(directory, image, mask, frames, summary, digest(directory/"manifest.json"))


def map_detections(detections, metadata, matrix, valid_mask):
    observations, rejected = [], []
    height, width = valid_mask.shape
    for index, detection in enumerate(detections):
        point = project_points(matrix, [detection["point"]])[0]
        x,y = np.rint(point).astype(int)
        if not 0 <= x < width or not 0 <= y < height or valid_mask[y,x] == 0:
            rejected.append(dict(detection_index=index, reason="outside_valid_map"))
            continue
        polygon = project_points(matrix, detection["contour"].reshape(-1,2)).astype(np.float32)
        observations.append(dict(observation_id=f"I{metadata['image_id']:02d}-D{index:03d}",
            image_id=metadata["image_id"], source_frame_index=metadata["source_frame_index"],
            class_id=detection["class_id"], class_label=detection["class_label"],
            working_point=[float(v) for v in detection["point"]], map_point=point.tolist(),
            working_bbox=detection["bbox"], working_area=detection["area"], map_area=float(cv2.contourArea(polygon)),
            measurement_point_kind="color_contour_centroid", semantic_class_verified=False))
    return observations, rejected


class ObjectRegistry:
    """Static-color hypotheses; one observation per source image, no guessed measurements."""
    def __init__(self, options):
        self.radius = number(options.get("radius_px"), .1, 1000, "radius_px")
        self.margin = number(options.get("ambiguity_margin_px"), 0, self.radius, "ambiguity_margin_px")
        self.area_ratio = number(options.get("area_ratio"), 1, 100, "area_ratio")
        self.min_views = options["min_views"]
        if type(self.min_views) is not int or not 2 <= self.min_views <= 30:
            raise ValueError("Bestaetigung braucht unterschiedliche Quellbilder.")
        self.clusters, self.observations, self.processed_images = [], [], set()
        self.seen_observation_ids, self.seen_sources = set(), set()

    def compatible(self, observation, cluster):
        if observation["class_id"] != cluster[0]["class_id"]:
            return None
        positions = np.array([o["map_point"] for o in cluster])
        centre = np.median(positions, axis=0)
        distance = float(np.linalg.norm(np.asarray(observation["map_point"])-centre))
        anchor_distance = float(np.linalg.norm(np.asarray(observation["map_point"])-positions[0]))
        ratio = observation["map_area"]/float(np.median([o["map_area"] for o in cluster]))
        return distance if max(distance,anchor_distance) <= self.radius and 1/self.area_ratio <= ratio <= self.area_ratio else None

    def add_frame(self, image_id, observations):
        if type(image_id) is not int or image_id < 0 or image_id in self.processed_images:
            raise ValueError("Ein Quellbild darf nicht mehrfach zur Bestaetigung beitragen.")
        ids = [o["observation_id"] for o in observations]
        sources = {o["source_frame_index"] for o in observations}
        if (len(set(ids)) != len(ids) or any(o["image_id"] != image_id for o in observations)
                or any(identity in self.seen_observation_ids for identity in ids)
                or len(sources) > 1 or any(type(source) is not int or source < 0 or source in self.seen_sources for source in sources)):
            raise ValueError("Beobachtungen gehoeren nicht eindeutig zum Quellbild.")
        for observation in observations:
            point = np.asarray(observation["map_point"])
            if point.shape != (2,) or not np.isfinite(point).all() or not math.isfinite(observation["map_area"]) or observation["map_area"] <= 0:
                raise ValueError("Ungueltige Kartenbeobachtung.")
        self.processed_images.add(image_id)
        self.seen_observation_ids.update(ids)
        self.seen_sources.update(sources)
        observations = sorted(observations, key=lambda o: (o["class_id"], *o["map_point"], o["observation_id"]))
        edges = {}
        for i, observation in enumerate(observations):
            candidates = []
            for j, cluster in enumerate(self.clusters):
                cost = self.compatible(observation, cluster)
                if cost is not None:
                    candidates.append((cost,j))
            edges[i] = sorted(candidates)
        updates, new = [], []
        for i, observation in enumerate(observations):
            observation = dict(observation, object_id=None, association="ambiguous")
            candidates = edges[i]
            if not candidates:
                new.append(observation)
            else:
                cost,j = candidates[0]
                rivals = sorted((c,i2) for i2, choices in edges.items() for c,j2 in choices if j2 == j)
                unambiguous = (len(candidates) == 1 or candidates[1][0]-cost > self.margin)
                mutual = rivals[0][1] == i and (len(rivals) == 1 or rivals[1][0]-rivals[0][0] > self.margin)
                if unambiguous and mutual:
                    updates.append((j, observation))
            self.observations.append(observation)
        for j, observation in updates:
            observation.update(object_id=f"T{j+1:03d}", association="matched")
            self.clusters[j].append(observation)
        for observation in new:
            self.clusters.append([observation])
            observation.update(object_id=f"T{len(self.clusters):03d}", association="new")

    def objects(self):
        objects = []
        for index, cluster in enumerate(self.clusters):
            points = np.array([o["map_point"] for o in cluster])
            centre = np.median(points, axis=0)
            scatter = np.linalg.norm(points-centre, axis=1)
            objects.append(dict(object_id=f"T{index+1:03d}", class_id=cluster[0]["class_id"], class_label=cluster[0]["class_label"],
                status="confirmed" if len(cluster) >= self.min_views else "tentative", map_point=centre.tolist(),
                views=len(cluster), image_ids=[o["image_id"] for o in cluster],
                observation_ids=[o["observation_id"] for o in cluster], max_observed_scatter_px=float(max(scatter)),
                map_area_median=float(np.median([o["map_area"] for o in cluster])), semantic_class_verified=False))
        return objects
