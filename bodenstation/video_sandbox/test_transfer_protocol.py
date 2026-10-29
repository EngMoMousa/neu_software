"""Transfer checks must reject changing the experiment after inspecting results."""

import copy
import json
from pathlib import Path
import tempfile
import unittest
import hashlib
import zipfile

from reference_evaluation import PIPELINE_FILES, file_digest, pipeline_digest
from transfer_protocol import validate_protocol
from transfer_snapshot import create_snapshot


class TransferProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        (self.base / "testdata/annotations").mkdir(parents=True)
        (self.base / "profiles").mkdir()
        for name in (*PIPELINE_FILES, "reference_evaluation.py"):
            (self.base / name).write_text("frozen code fixture")
        (self.base / "testdata/mixkit_42.mp4").write_bytes(b"fixed source fixture")
        (self.base / "profiles/fixed.json").write_text('{"parameters": {}}')
        self.plan = dict(schema_version=1, clip="42", canvas_size=[640, 360], frame_count=3, fps=24.,
            video_sha256=file_digest(self.base / "testdata/mixkit_42.mp4"),
            pipeline_sha256=pipeline_digest(self.base), evaluator_sha256=file_digest(self.base / "reference_evaluation.py"),
            tolerance_px=8., sample_indices=[0, 2], annotation_file="mixkit_42.json", annotation_sha256=None,
            variants=[dict(run_id="tracking_hull", baseline=False, profile="fixed.json",
                           profile_sha256=file_digest(self.base / "profiles/fixed.json"))])
        self.annotations = dict(schema_version=1, video_sha256=self.plan["video_sha256"], canvas_size=[640, 360],
            point_definition="hull_bbox_bottom_center", annotator="test fixture",
            samples=[dict(frame_index=0, visibility="visible", bbox=[10, 20, 8, 6]),
                     dict(frame_index=2, visibility="absent")])
        self.save_annotations()

    def save_annotations(self):
        path = self.base / "testdata/annotations/mixkit_42.json"
        path.write_text(json.dumps(self.annotations))
        self.plan["annotation_sha256"] = file_digest(path)

    def test_frozen_experiment_passes_without_mutating_the_plan(self):
        before = copy.deepcopy(self.plan)
        validate_protocol(self.plan, self.base, self.annotations)
        self.assertEqual(before, self.plan)

    def test_changes_to_source_pipeline_profile_or_scorer_are_rejected(self):
        for name in ("testdata/mixkit_42.mp4", PIPELINE_FILES[0], "profiles/fixed.json", "reference_evaluation.py"):
            path = self.base / name
            original = path.read_bytes()
            path.write_bytes(original+b"changed")
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_protocol(self.plan, self.base, self.annotations)
            path.write_bytes(original)

    def test_annotation_edit_after_lock_is_rejected(self):
        self.annotations["samples"][0]["bbox"][0] += 1
        (self.base / "testdata/annotations/mixkit_42.json").write_text(json.dumps(self.annotations))
        with self.assertRaisesRegex(ValueError, "referenzen"):
            validate_protocol(self.plan, self.base, self.annotations)

    def test_unsealed_references_cannot_be_scored(self):
        self.plan["annotation_sha256"] = None
        with self.assertRaises(ValueError):
            validate_protocol(self.plan, self.base, self.annotations)

    def test_new_reference_frames_cannot_replace_predeclared_samples(self):
        self.annotations["samples"][1]["frame_index"] = 1
        self.save_annotations()
        with self.assertRaisesRegex(ValueError, "Stichproben"):
            validate_protocol(self.plan, self.base, self.annotations)

    def test_larger_tolerance_and_invalid_clock_are_rejected(self):
        for changes in (dict(tolerance_px=12), dict(fps=float("nan")), dict(fps=0), dict(frame_count=True)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_protocol(dict(self.plan, **changes), self.base, self.annotations)

    def test_unsafe_names_and_duplicate_runs_are_rejected(self):
        for variants in ([dict(self.plan["variants"][0], profile="../fixed.json")],
                         [dict(self.plan["variants"][0], run_id="../result")], self.plan["variants"]*2):
            with self.subTest(variants=variants), self.assertRaises(ValueError):
                validate_protocol(dict(self.plan, variants=variants), self.base, self.annotations)

    def test_replay_archive_contains_verified_sources_and_no_video_or_environment(self):
        for name in ("requirements.txt", "run_demo.sh", "run_transfer_evaluation.sh"):
            (self.base / name).write_text("fixture")
        for name in ("sources.json", "transfer_protocol.json"):
            (self.base / "testdata" / name).write_text("{}")
        target = self.base / "snapshot.zip"
        manifest = create_snapshot(self.base, target)
        original = target.read_bytes()
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(json.loads(archive.read("SNAPSHOT_SHA256.json")), manifest)
            self.assertIn("REPLAY.txt", manifest)
            self.assertIn("testdata/transfer_protocol.json", manifest)
            self.assertFalse(any(name.endswith(".mp4") or ".venv" in name for name in archive.namelist()))
            for name, digest in manifest.items():
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
        create_snapshot(self.base, target)
        self.assertEqual(original, target.read_bytes())


if __name__ == "__main__":
    unittest.main()
