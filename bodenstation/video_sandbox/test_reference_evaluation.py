import copy
import math
import tempfile
import unittest
from pathlib import Path

from reference_evaluation import (PIPELINE_FILES, evaluate_references, file_digest, pipeline_digest,
                                  validate_annotations, validate_run_provenance, validate_run_artifacts)


class ReferenceEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.annotations = {"schema_version": 1, "video_sha256": "a"*64, "canvas_size": [640, 360],
            "point_definition": "hull_bbox_bottom_center", "annotator": "test references",
            "samples": [{"frame_index": i, "visibility": "visible", "bbox": [8+10*i, 8, 4, 2]}
                        for i in range(3)] + [{"frame_index": i, "visibility": "absent"} for i in (3, 4)]}
        predictions = {0: (10, 10), 1: (40, 10), 3: (5, 5)}
        self.measurements = [{"frame_index": i, "video_time_seconds": i/10,
                              "measurement_x": point[0], "measurement_y": point[1], "track_id": 1}
                             for i, point in predictions.items()]
        self.frames = [{"frame_index": i, "video_time_seconds": i/10,
                        "measured": int(i in predictions), "candidate_count": int(i in predictions),
                        "measurement_x": predictions[i][0] if i in predictions else "",
                        "measurement_y": predictions[i][1] if i in predictions else ""} for i in range(5)]

    def score(self, **overrides):
        arguments = dict(measurements=self.measurements, frames=self.frames, annotations=self.annotations,
                         video_sha256="a"*64, canvas_size=[640, 360], frame_count=5, fps=10, tolerance_px=8)
        return evaluate_references(**dict(arguments, **overrides))

    def test_distinguishes_matches_wrong_positions_misses_and_false_positives(self):
        metrics, rows = self.score()
        self.assertEqual([row["outcome"] for row in rows],
                         ["matched", "mislocalized", "missed", "false_positive", "correct_absence"])
        self.assertAlmostEqual(metrics["precision"], 1/3)
        self.assertAlmostEqual(metrics["recall"], 1/3)
        self.assertAlmostEqual(metrics["f1"], 1/3)
        self.assertAlmostEqual(metrics["position_error_rms_px"], math.sqrt(200))
        self.assertEqual(metrics["position_error_max_px"], 20)

    def test_uncertain_samples_are_explicitly_excluded(self):
        data = copy.deepcopy(self.annotations)
        data["samples"][2] = {"frame_index": 2, "visibility": "uncertain"}
        metrics, rows = self.score(annotations=data)
        self.assertEqual(metrics["excluded"], 1)
        self.assertEqual(metrics["missed"], 0)
        self.assertEqual(rows[2]["outcome"], "excluded")

    def test_no_predictions_do_not_claim_zero_error_or_perfect_precision(self):
        frames = [dict(row, measured=0, candidate_count=0, measurement_x="", measurement_y="") for row in self.frames]
        metrics, _ = self.score(measurements=[], frames=frames)
        self.assertIsNone(metrics["precision"])
        self.assertEqual(metrics["recall"], 0)
        self.assertIsNone(metrics["position_error_rms_px"])
        self.assertEqual(metrics["longest_measurement_gap_frames"], 5)

    def test_absent_only_references_have_no_recall_denominator(self):
        data = dict(self.annotations, samples=[{"frame_index": 4, "visibility": "absent"}])
        metrics, _ = self.score(annotations=data)
        self.assertIsNone(metrics["recall"])
        self.assertEqual(metrics["correct_absence"], 1)

    def test_duplicate_or_missing_frame_rows_are_rejected(self):
        for frames in (self.frames[:-1], self.frames+[self.frames[0]]):
            with self.subTest(frames=len(frames)), self.assertRaises(ValueError):
                self.score(frames=frames)

    def test_protocol_and_measurement_disagreement_is_rejected(self):
        frames = copy.deepcopy(self.frames)
        frames[0]["measurement_x"] += 1
        with self.assertRaises(ValueError):
            self.score(frames=frames)
        with self.assertRaises(ValueError):
            self.score(measurements=self.measurements[:-1])

    def test_nonfinite_coordinates_and_wrong_source_time_are_rejected(self):
        for key, value in (("measurement_x", float("nan")), ("video_time_seconds", .1)):
            rows = copy.deepcopy(self.measurements)
            rows[0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.score(measurements=rows)

    def test_invalid_annotation_source_box_and_visibility_are_rejected(self):
        variants = []
        wrong_source = dict(self.annotations, video_sha256="b"*64)
        variants.append(wrong_source)
        for sample in ({"frame_index": 0, "visibility": "visible", "bbox": [639, 1, 5, 5]},
                       {"frame_index": 0, "visibility": "absent", "bbox": [1, 1, 5, 5]},
                       {"frame_index": 5, "visibility": "absent"}):
            variants.append(dict(self.annotations, samples=[sample]))
        variants.append(dict(self.annotations, samples=[self.annotations["samples"][0]]*2))
        for data in variants:
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.score(annotations=data)

    def test_source_profile_and_code_fingerprints_are_required(self):
        expected = dict(video_sha256="video", profile_sha256="profile", pipeline_sha256="code")
        validate_run_provenance({"provenance": expected}, "video", "profile", "code")
        for change in (None, dict(expected, pipeline_sha256="old"), dict(expected, profile_sha256="other")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_run_provenance({"provenance": change}, "video", "profile", "code")

    def test_pipeline_fingerprint_changes_when_implementation_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in PIPELINE_FILES:
                Path(directory, name).write_text("one")
            before = pipeline_digest(directory)
            Path(directory, PIPELINE_FILES[0]).write_text("two")
            self.assertNotEqual(before, pipeline_digest(directory))

    def test_changed_result_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = [Path(directory, name) for name in ("measurements.csv", "frames.csv", "annotated.mp4")]
            for path in paths:
                path.write_bytes(b"original")
            summary = {"artifacts": {path.name: file_digest(path) for path in paths}}
            validate_run_artifacts(summary, directory)
            paths[0].write_bytes(b"edited")
            with self.assertRaises(ValueError):
                validate_run_artifacts(summary, directory)


if __name__ == "__main__":
    unittest.main()
