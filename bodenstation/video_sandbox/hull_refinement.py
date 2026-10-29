"""Experimental local hull estimate around a colour seed, without temporal prediction.

Lab background statistics come from a local border. Connected foreground is
retained only when it overlaps the seed. A component escaping the search window
is cut back to the seed on that side (often a wake); this is explicitly reported
as boundary_limited, never as a verified complete hull or ground contact.
"""

import cv2
import numpy as np


def refine_hull(frame, candidate, roi):
    result = dict(candidate)
    result.update(seed_measurement_point=candidate["measurement_point"],
                  measurement_bbox=candidate["bbox"], refinement_status="no_extension")
    x, y, w, h = candidate["bbox"]
    rx0, ry0, rx1, ry1 = roi
    x0, y0 = max(rx0, x-w), max(ry0, y-h)
    x1, y1 = min(rx1, x+2*w), min(ry1, y+2*h)
    crop = frame[y0:y1, x0:x1]
    if min(crop.shape[:2]) < 9:
        result["refinement_status"] = "insufficient_context"
        return result
    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB).astype(float)
    border = np.concatenate([lab[:3].reshape(-1, 3), lab[-3:].reshape(-1, 3),
                             lab[:, :3].reshape(-1, 3), lab[:, -3:].reshape(-1, 3)])
    background = np.median(border, axis=0)
    scale = np.maximum(np.median(abs(border-background), axis=0)*1.4826, [4, 2, 2])
    distance = np.sqrt(np.sum(((lab-background)/scale)**2, axis=2))
    mask = (distance > 3).astype(np.uint8)*255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN,
                           cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    sx, sy = x-x0, y-y0

    def component():
        _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
        ids, counts = np.unique(labels[sy:sy+h, sx:sx+w], return_counts=True)
        valid = ids > 0
        return stats[ids[valid][counts[valid].argmax()]] if valid.any() else None

    limited = False
    # Recompute after clipping; removing a wake may disconnect other clutter.
    for _ in range(2):
        box = component()
        if box is None:
            result["refinement_status"] = "no_connected_foreground"
            return result
        xx, yy, ww, hh, _ = box
        if xx <= 1:
            mask[:, :sx] = 0
            limited = True
        if xx+ww >= mask.shape[1]-1:
            mask[:, sx+w:] = 0
            limited = True
        if yy <= 1:
            mask[:sy, :] = 0
            limited = True
        if yy+hh >= mask.shape[0]-1:
            mask[sy+h:, :] = 0
            limited = True
    box = component()
    if box is None:
        result["refinement_status"] = "no_connected_foreground"
        return result
    xx, yy, ww, hh, _ = map(int, box)
    # Keep all observed seed pixels in the measurement box.
    left, top = min(x, x0+xx), min(y, y0+yy)
    right, bottom = max(x+w, x0+xx+ww), max(y+h, y0+yy+hh)
    result.update(measurement_bbox=(left, top, right-left, bottom-top),
                  measurement_point=(left+(right-left)//2, bottom),
                  refinement_status="boundary_limited" if limited else "local_estimate")
    return result
