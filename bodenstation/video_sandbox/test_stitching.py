from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from stitching import (StitchingConfig, StitchingError, check_pair_geometry, compose,
    estimate_pair, project_points, projected_corners, stitch_images)
from run_stitching import extract_frames, verify_existing, write_manifest


def planar_views():
    rng = np.random.default_rng(42)
    ground = cv2.GaussianBlur(rng.integers(25, 210, (600, 1000, 3), dtype=np.uint8), (3, 3), 0)
    for index in range(120):
        x, y = rng.integers([15, 15], [980, 580])
        cv2.circle(ground, (int(x), int(y)), int(rng.integers(3, 14)), tuple(int(x) for x in rng.integers(0, 255, 3)), -1)
    for y in range(40, 580, 80):
        for x in range(30, 960, 100):
            cv2.putText(ground, f"{x}-{y}", (x, y), cv2.FONT_HERSHEY_SIMPLEX, .45, (240, 240, 240), 1)
    images, known = [], []
    for index, x in enumerate((20, 180, 340)):
        crop = np.array([[1., 0, -x], [0, 1., -60], [0, 0, 1.]])
        perspective = np.array([[1., .006*index, 0], [-.004*index, 1, 0], [index*2e-5, -index*1e-5, 1.]])
        matrix = perspective @ crop
        images.append(cv2.warpPerspective(ground, matrix, (560, 360)))
        known.append(matrix)
    return images, known


class StitchingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv2.setNumThreads(1)
        cls.images, cls.known = planar_views()

    def test_real_feature_registration_maps_projective_views_to_known_plane(self):
        result = stitch_images(self.images)
        probes = np.array([[50, 50], [250, 60], [480, 100], [80, 280], [460, 300]], float)
        errors = []
        for index, estimated in enumerate(result.transforms):
            truth = result.anchor_to_map @ self.known[0] @ np.linalg.inv(self.known[index])
            errors.extend(np.linalg.norm(project_points(estimated, probes)-project_points(truth, probes), axis=1))
        self.assertLess(max(errors), 1.0)
        self.assertGreater(result.summary["covered_area_relative_to_first"], 1.4)
        self.assertGreater(int((result.coverage > 1).sum()), 0)
        for pair in result.registrations:
            self.assertFalse(np.any(pair.inlier_mask & ~pair.fit_mask))
            self.assertGreaterEqual(pair.diagnostics["held_out_matches"], 4)

    def test_seeded_registration_is_repeatable(self):
        a = estimate_pair(self.images[1], self.images[0])
        b = estimate_pair(self.images[1], self.images[0])
        np.testing.assert_allclose(a.homography, b.homography, atol=1e-10)
        np.testing.assert_array_equal(a.fit_mask, b.fit_mask)

    def test_featureless_images_are_rejected_instead_of_becoming_a_map(self):
        with self.assertRaisesRegex(StitchingError, "Bildmerkmale"):
            stitch_images([np.zeros((160, 240, 3), np.uint8)]*2)

    def test_unrelated_textures_do_not_produce_a_map(self):
        rng = np.random.default_rng(19)
        images = [rng.integers(0, 255, (300, 400, 3), dtype=np.uint8) for _ in range(2)]
        with self.assertRaises(StitchingError):
            stitch_images(images)

    def test_small_moving_textured_patch_is_not_accepted_as_ground_registration(self):
        source = np.zeros((1000, 1000, 3), np.uint8)
        source[100:260, 100:260] = self.images[0][80:240, 100:260]
        target = np.zeros_like(source)
        target[130:290, 120:280] = source[100:260, 100:260]
        with self.assertRaisesRegex(StitchingError, "kleinen Bildbereich"):
            estimate_pair(source, target)

    def test_horizon_crossing_singular_and_mirrored_warps_are_rejected(self):
        matrices = [np.zeros((3, 3)), np.diag([-1., 1., 1.]), np.array([[1.,0,0],[0,1.,0],[-.01,0,1.]])]
        for matrix in matrices:
            with self.subTest(matrix=matrix), self.assertRaises(StitchingError):
                projected_corners(matrix, (100, 200, 3))

    def test_too_little_overlap_is_rejected(self):
        matrix = np.array([[1.,0,180],[0,1.,0],[0,0,1.]])
        with self.assertRaisesRegex(StitchingError, "Ueberlappung"):
            check_pair_geometry(matrix, (100, 200, 3), (100, 200, 3), StitchingConfig())

    def test_canvas_limits_prevent_unbounded_allocation(self):
        image = np.zeros((80, 120, 3), np.uint8)
        matrix = np.array([[1.,0,1e7],[0,1.,0],[0,0,1.]])
        with self.assertRaisesRegex(StitchingError, "Arbeitsgrenzen"):
            compose([image, image], [np.eye(3), matrix])

    def test_black_ground_pixels_remain_valid_and_negative_coordinates_are_translated(self):
        image = np.zeros((64, 64, 3), np.uint8)
        image[:, 32:] = 200
        matrix = np.array([[1.,0,-80],[0,1.,0],[0,0,1.]])
        result = compose([image, image], [np.eye(3), matrix])
        np.testing.assert_allclose(project_points(result.transforms[0], [[0,0]]), [[80,0]])
        self.assertEqual(int(result.coverage[20, 90]), 1)
        self.assertTrue((result.image[20, 90] == 0).all())
        self.assertEqual(int(result.coverage[20, 70]), 0)

    def test_invalid_configuration_and_point_projection_are_rejected(self):
        for options in (dict(ratio=1), dict(min_inliers=3), dict(max_canvas_pixels=True)):
            with self.assertRaises(ValueError):
                StitchingConfig(**options)
        with self.assertRaises(StitchingError):
            project_points(np.eye(3), [[float("nan"), 0]])

    def test_video_extraction_retains_exact_indices_and_resize_pixel_geometry(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"input.avi"
            writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (320, 240))
            self.assertTrue(writer.isOpened())
            for index in range(5):
                writer.write(np.full((240,320,3), 30+index*20, np.uint8))
            writer.release()
            images, metadata, info = extract_frames(path, [0,2,4], 160)
            self.assertEqual(images[0].shape, (120,160,3))
            self.assertEqual([row["source_frame_index"] for row in metadata], [0,2,4])
            self.assertEqual(info["fps"], 10)
            np.testing.assert_allclose(project_points(metadata[0]["source_to_work"], [[.5,.5]]), [[0,0]])
            for indices in ([0,0], [2,0], [0,8]):
                with self.assertRaises(StitchingError):
                    extract_frames(path, indices, 160)

    def test_saved_result_verification_rejects_tampering_and_changed_parameters(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            provenance = dict(video_sha256="test", configuration=asdict(StitchingConfig()))
            summary = dict(status="completed", images=2, provenance=provenance)
            names = ["transforms.json", "mosaic.png", "footprints.png", "valid_mask.png", "coverage_count.png", "coverage_preview.png", "frame_00.png", "frame_01.png", "matches_01.jpg"]
            for name in names:
                (output/name).write_bytes(b"test artifact")
            (output/"summary.json").write_text(json.dumps(summary))
            write_manifest(output)
            self.assertEqual(verify_existing(output, provenance)["status"], "completed")
            with self.assertRaises(StitchingError):
                verify_existing(output, dict(provenance, video_sha256="other"))
            (output/"mosaic.png").write_bytes(b"changed")
            with self.assertRaises(StitchingError):
                verify_existing(output, provenance)
