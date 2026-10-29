"""Render a local reference plane with equal scales and explicit demo units."""

import cv2
import numpy as np


def ground_segments(calibration, points, smoothing=1):
    segments, current = [], []
    for point in points:
        projected = calibration.project(point) if point is not None else None
        if projected is None:
            if current:
                segments.append(current)
                current = []
        else:
            current.append(projected)
    if current:
        segments.append(current)
    radius = max(0, int(smoothing) // 2)
    return [[tuple(np.mean(segment[max(0, i-radius):i+radius+1], axis=0))
             for i in range(len(segment))] for segment in segments]


def render_ground_map(calibration, points, width, height, status, smoothing=1):
    image = np.full((height, width, 3), 245, dtype=np.uint8)
    minimum = calibration.references[:, 2:].min(axis=0)
    maximum = calibration.references[:, 2:].max(axis=0)
    span = np.maximum(maximum - minimum, 1e-9)
    scale = min(max(1, width-90)/span[0], max(1, height-75)/span[1])
    left = (width-span[0]*scale)/2
    bottom = height-40-(height-75-span[1]*scale)/2

    def screen(point):
        return (int(round(left+(point[0]-minimum[0])*scale)),
                int(round(bottom-(point[1]-minimum[1])*scale)))

    upper_left = screen((minimum[0], maximum[1]))
    lower_right = screen((maximum[0], minimum[1]))
    cv2.rectangle(image, upper_left, lower_right, (120, 120, 120), 1)
    for fraction in (0, .25, .5, .75, 1):
        x, y = minimum + span*fraction
        px, _ = screen((x, minimum[1]))
        _, py = screen((minimum[0], y))
        cv2.line(image, (px, upper_left[1]), (px, lower_right[1]), (215, 215, 215), 1)
        cv2.line(image, (upper_left[0], py), (lower_right[0], py), (215, 215, 215), 1)
        cv2.putText(image, f"{x:g}", (px-10, lower_right[1]+17), cv2.FONT_HERSHEY_SIMPLEX, .35, (60, 60, 60), 1)
        cv2.putText(image, f"{y:g}", (max(1, upper_left[0]-36), py+4), cv2.FONT_HERSHEY_SIMPLEX, .35, (60, 60, 60), 1)
    hull = cv2.convexHull(calibration.references[:, 2:].astype(np.float32))[:, 0]
    polygon = np.array([screen(point) for point in hull], dtype=np.int32).reshape(-1, 1, 2)
    cv2.polylines(image, [polygon], True, (140, 140, 140), 1, cv2.LINE_AA)
    segments = ground_segments(calibration, points, smoothing)
    for segment in segments:
        projected = np.array([screen(point) for point in segment], dtype=np.int32).reshape(-1, 1, 2)
        if len(segment) > 1:
            cv2.polylines(image, [projected], False, (0, 145, 255), 2, cv2.LINE_AA)
        cv2.circle(image, screen(segment[0]), 4, (70, 130, 70), -1, cv2.LINE_AA)
    if segments and points[-1] is not None and calibration.project(points[-1]) is not None:
        cv2.circle(image, screen(segments[-1][-1]), 5, (0, 0, 220), -1, cv2.LINE_AA)
    label = "DEMO-Bodenkarte [m, synthetisch]" if calibration.unit == "synthetic_m" else "Lokale Bodenkarte [m]"
    cv2.putText(image, f"{label}  {status}", (10, 18), cv2.FONT_HERSHEY_SIMPLEX, .43, (40, 40, 40), 1, cv2.LINE_AA)
    cv2.putText(image, "X [m] ->", (width//2-20, height-7), cv2.FONT_HERSHEY_SIMPLEX, .35, (60, 60, 60), 1)
    cv2.putText(image, "Y [m]", (8, 34), cv2.FONT_HERSHEY_SIMPLEX, .35, (60, 60, 60), 1)
    return image
