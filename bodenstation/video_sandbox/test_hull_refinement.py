"""Geometry and failure checks; synthetic fixtures do not establish real accuracy."""

import unittest

import cv2
import numpy as np

from hull_refinement import refine_hull


class HullRefinementTests(unittest.TestCase):
    def scene(self, flip=False):
        frame = np.full((100, 200, 3), (110, 65, 35), np.uint8)
        cv2.rectangle(frame, (80, 40), (124, 51), (180, 180, 180), -1)
        cv2.rectangle(frame, (80, 41), (103, 49), (0, 200, 220), -1)
        cv2.rectangle(frame, (20, 45), (79, 48), (180, 180, 180), -1)
        if flip:
            frame = cv2.flip(frame, 1)
        x = 96 if flip else 80
        return frame, dict(bbox=(x, 41, 24, 9), measurement_point=(x+12, 50))

    def test_extends_hull_but_limits_connected_wake_in_both_directions(self):
        for flip in (False, True):
            frame, seed = self.scene(flip)
            result = refine_hull(frame, seed, (0, 0, 200, 100))
            self.assertEqual(result["measurement_bbox"], (75 if flip else 80, 40, 45, 12))
            self.assertEqual(result["refinement_status"], "boundary_limited")
            self.assertEqual(result["seed_measurement_point"], seed["measurement_point"])
            self.assertNotIn("measurement_bbox", seed)
            self.assertEqual(result["bbox"], seed["bbox"])

    def test_no_foreground_keeps_original_measurement_and_reports_failure(self):
        frame, seed = self.scene()
        frame[:] = (110, 65, 35)
        result = refine_hull(frame, seed, (0, 0, 200, 100))
        self.assertEqual(result["measurement_point"], seed["measurement_point"])
        self.assertEqual(result["refinement_status"], "no_connected_foreground")

    def test_roi_and_image_boundary_are_respected(self):
        frame, seed = self.scene()
        result = refine_hull(frame, seed, (80, 39, 116, 53))
        x, y, w, h = result["measurement_bbox"]
        self.assertGreaterEqual(x, 80)
        self.assertGreaterEqual(y, 39)
        self.assertLessEqual(x+w, 116)
        self.assertLessEqual(y+h, 53)

    def test_insufficient_context_falls_back_explicitly(self):
        frame, seed = self.scene()
        result = refine_hull(frame, seed, (80, 41, 104, 49))
        self.assertEqual(result["refinement_status"], "insufficient_context")
        self.assertEqual(result["measurement_point"], seed["measurement_point"])


if __name__ == "__main__":
    unittest.main()
