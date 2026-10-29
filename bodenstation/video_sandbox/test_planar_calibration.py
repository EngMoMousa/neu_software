import tempfile
import unittest
from pathlib import Path

import numpy as np

from planar_calibration import PlanarCalibration
from planar_map import ground_segments


def example_payload():
    return {"schema_version": 1, "camera_fixed": True, "reference_kind": "synthetic",
            "canvas_size": [640, 360], "video_sha256": "a"*64, "reference_frame_index": 0,
            "max_error_m": .001,
            "reference_points": [[100, 300, 0, 0], [500, 300, 20, 0],
                                 [500, 100, 20, 10], [100, 100, 0, 10]],
            "control_points": [[300, 200, 10, 5]]}


class PlanarCalibrationTests(unittest.TestCase):
    def test_known_affine_geometry_and_axis_direction(self):
        calibration = PlanarCalibration(example_payload())
        np.testing.assert_allclose(calibration.project((200, 150)), (5, 7.5), atol=1e-7)
        self.assertEqual(calibration.unit, "synthetic_m")
        self.assertLess(calibration.control_errors.max(), 1e-7)

    def test_projective_geometry_on_held_out_points(self):
        data = example_payload()
        matrix = np.array([[.04, .01, -2], [.005, -.05, 15], [.0002, .0004, 1]])
        def project(points):
            points = np.asarray(points, dtype=float)
            homogeneous = np.column_stack((points, np.ones(len(points)))) @ matrix.T
            return homogeneous[:, :2]/homogeneous[:, 2:]
        image = np.array(data["reference_points"])[:, :2]
        data["reference_points"] = np.column_stack((image, project(image))).tolist()
        controls = np.array([[240, 170], [420, 220]])
        data["control_points"] = np.column_stack((controls, project(controls))).tolist()
        calibration = PlanarCalibration(data)
        np.testing.assert_allclose(calibration.project((350, 250)), project([[350, 250]])[0], atol=1e-5)

    def test_outside_reference_area_is_not_extrapolated(self):
        calibration = PlanarCalibration(example_payload())
        self.assertIsNone(calibration.project((50, 200)))
        self.assertIsNone(calibration.project((float("nan"), 200)))
        self.assertIsNotNone(calibration.project((100, 300)))

    def test_save_and_load_preserve_id_and_transform(self):
        calibration = PlanarCalibration(example_payload())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"calibration.json"
            calibration.save(path)
            loaded = PlanarCalibration.load(path)
            self.assertEqual(calibration.calibration_id, loaded.calibration_id)
            np.testing.assert_allclose(calibration.matrix, loaded.matrix)

    def test_wrong_video_and_canvas_are_rejected(self):
        calibration = PlanarCalibration(example_payload())
        calibration.validate_context("a"*64, [640, 360])
        for digest, size in (("b"*64, [640, 360]), ("a"*64, [1280, 720])):
            with self.subTest(digest=digest, size=size), self.assertRaises(ValueError):
                calibration.validate_context(digest, size)

    def test_missing_or_nonindependent_controls_are_rejected(self):
        for controls in ([], [[100, 300, 0, 0]], [[50, 200, 0, 5]]):
            data = example_payload()
            data["control_points"] = controls
            with self.subTest(controls=controls), self.assertRaises(ValueError):
                PlanarCalibration(data)

    def test_control_error_rejects_wrong_correspondence(self):
        data = example_payload()
        data["control_points"][0][2] += .1
        with self.assertRaisesRegex(ValueError, "Kontrollfehler"):
            PlanarCalibration(data)

    def test_degenerate_geometry_duplicates_and_nonfinite_values_are_rejected(self):
        for modification in ("collinear", "duplicate", "nan", "outside", "collapsed_ground"):
            data = example_payload()
            if modification == "collinear":
                for index, row in enumerate(data["reference_points"]):
                    row[:2] = [100+100*index, 150]
            elif modification == "duplicate":
                data["reference_points"][1] = list(data["reference_points"][0])
            elif modification == "nan":
                data["reference_points"][0][0] = float("nan")
            elif modification == "outside":
                data["reference_points"][0][0] = -1
            else:
                for row in data["reference_points"]:
                    row[2:] = [0, 0]
            with self.subTest(modification=modification), self.assertRaises(ValueError):
                PlanarCalibration(data)

    def test_horizon_inside_reference_area_is_rejected(self):
        data = example_payload()
        matrix = np.array([[1., 0, 0], [0, 1, 0], [.01, 0, -3]])
        for key in ("reference_points", "control_points"):
            # Separate control avoids a point exactly on the singular horizon.
            if key == "control_points":
                data[key] = [[250, 200, 0, 0]]
            for row in data[key]:
                result = matrix @ [row[0], row[1], 1]
                row[2:] = (result[:2]/result[2]).tolist()
        with self.assertRaisesRegex(ValueError, "Horizont"):
            PlanarCalibration(data)

    def test_no_world_units_without_camera_confirmation(self):
        data = example_payload()
        data["camera_fixed"] = False
        with self.assertRaises(ValueError):
            PlanarCalibration(data)

    def test_gaps_and_points_outside_plane_split_world_path(self):
        calibration = PlanarCalibration(example_payload())
        segments = ground_segments(calibration, [(200, 200), (220, 200), None, (400, 200),
                                                 (50, 50), (420, 200)], smoothing=1)
        self.assertEqual([len(segment) for segment in segments], [2, 1, 1])
        np.testing.assert_allclose(segments[0], [(5, 5), (6, 5)], atol=1e-7)


if __name__ == "__main__":
    unittest.main()
