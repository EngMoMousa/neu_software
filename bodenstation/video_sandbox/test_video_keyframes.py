from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from object_map_fixture import make_fixture
from object_mapping import load_bundle
from run_video_mapping import run_mapping
from stitching import StitchingError
from video_keyframes import KeyframeSelector,SelectionConfig,candidate_indices,pair_novelty,sample_video


class KeyframeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv2.setNumThreads(1)
        cls.images,cls.metadata,_ = make_fixture()

    def test_candidate_plan_includes_endpoint_and_refuses_unbounded_work(self):
        config=SelectionConfig()
        self.assertEqual(candidate_indices(27,10.,config),[0,5,10,15,20,25,26])
        with self.assertRaises(StitchingError):candidate_indices(100000,30.,config)
        for fps in [0.,float("nan")]:
            with self.assertRaises(StitchingError):candidate_indices(27,fps,config)

    def test_invalid_parameters_are_rejected(self):
        for changes in [dict(sample_seconds=0),dict(min_sharpness=float("nan")),dict(max_width=True),
                        dict(min_new_fraction=1),dict(max_keyframes=31),dict(max_candidates=1),dict(crop_top_fraction=.8)]:
            with self.assertRaises(ValueError):SelectionConfig(**changes)

    def test_identical_and_blurred_frames_do_not_add_keyframes(self):
        selector=KeyframeSelector()
        selector.add(self.images[0],self.metadata[0])
        duplicate=dict(self.metadata[0],source_frame_index=1)
        self.assertEqual(selector.add(self.images[0],duplicate)["decision"],"redundant")
        blurred=cv2.GaussianBlur(self.images[0],(51,51),12)
        self.assertEqual(selector.add(blurred,dict(duplicate,source_frame_index=2))["decision"],"low_sharpness")
        self.assertEqual(selector.add(self.images[1],dict(self.metadata[1],source_frame_index=3))["decision"],"selected")
        self.assertEqual([m["source_frame_index"] for m in selector.metadata],[0,3])

    def test_cut_is_rejected_without_changing_last_accepted_anchor(self):
        selector=KeyframeSelector()
        selector.add(self.images[0],self.metadata[0])
        rng=np.random.default_rng(8)
        cut=cv2.GaussianBlur(rng.integers(0,255,self.images[0].shape,dtype=np.uint8),(3,3),0)
        row=selector.add(cut,dict(self.metadata[1],source_frame_index=1))
        self.assertEqual(row["decision"],"registration_rejected")
        recovered=selector.add(self.images[1],dict(self.metadata[1],source_frame_index=2))
        self.assertEqual(recovered["decision"],"selected")
        self.assertEqual(recovered["reference_source_frame"],0)

    def test_resource_limit_and_repeated_indices_are_explicit(self):
        selector=KeyframeSelector(SelectionConfig(max_keyframes=2))
        for image,meta in zip(self.images,self.metadata):selector.add(image,meta)
        self.assertEqual(len(selector.images),2)
        self.assertEqual(selector.decisions[-1]["decision"],"keyframe_limit")
        self.assertFalse(selector.report({})["sampled_tail_connected"])
        with self.assertRaises(ValueError):selector.add(self.images[-1],self.metadata[-1])

    def test_new_area_and_motion_have_known_translation_and_rotation(self):
        shape=(400,600,3)
        result=pair_novelty(np.eye(3),shape,shape)
        self.assertAlmostEqual(result["new_fraction"],0.,places=5)
        self.assertAlmostEqual(result["corner_motion_fraction"],0.,places=5)
        shifted=pair_novelty(np.array([[1.,0,60],[0,1.,0],[0,0,1.]]),shape,shape)
        self.assertAlmostEqual(shifted["new_fraction"],60/599,places=5)
        rotated=np.vstack([cv2.getRotationMatrix2D((300,200),20,1.),[0,0,1]])
        self.assertGreater(pair_novelty(rotated,shape,shape)["corner_motion_fraction"],.1)

    def test_final_small_useful_view_is_kept_but_static_endpoint_is_not(self):
        moved=cv2.warpAffine(self.images[0],np.array([[1.,0,20],[0,1.,0]]),(700,450))
        selector=KeyframeSelector();selector.add(self.images[0],self.metadata[0])
        meta=dict(self.metadata[0],source_frame_index=1)
        self.assertEqual(selector.add(moved,meta)["decision"],"redundant")
        row=selector.add(moved,dict(meta,source_frame_index=2),final=True)
        self.assertEqual(row["decision"],"selected")
        self.assertTrue(row["selected_as_endpoint"])
        other=KeyframeSelector();other.add(self.images[0],self.metadata[0])
        self.assertEqual(other.add(self.images[0],meta,final=True)["decision"],"redundant")


class VideoMappingIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv2.setNumThreads(1)
        cls.images,_,_=make_fixture()

    def video(self,path,images):
        writer=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*"MJPG"),10,(700,450))
        self.assertTrue(writer.isOpened())
        for image in images:writer.write(image)
        writer.release()

    def test_real_decode_resize_and_source_indices_remain_consistent(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"test.avi";self.video(path,self.images)
            rows=list(sample_video(path,SelectionConfig(sample_seconds=.1,max_width=350)))
            self.assertEqual(len(rows),4)
            self.assertEqual(rows[-1][1]["source_frame_index"],3)
            self.assertEqual(rows[0][0].shape,(225,350,3))
            np.testing.assert_allclose(rows[0][1]["source_to_work"],[[.5,0,-.25],[0,.5,-.25],[0,0,1]])

    def test_complete_bundle_reuses_only_verified_inputs_and_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);video=root/"test.avi";output=root/"map"
            self.video(video,self.images)
            config=SelectionConfig(sample_seconds=.1)
            summary=run_mapping(video,output,config)
            self.assertEqual(summary["status"],"completed")
            self.assertEqual(summary["selected_frame_indices"],[0,1,2,3])
            self.assertTrue(summary["sampled_tail_connected"])
            self.assertEqual(len(load_bundle(output).frames),4)
            self.assertEqual(run_mapping(video,output,config),summary)
            with self.assertRaises(StitchingError):run_mapping(video,output,replace(config,min_sharpness=13.))
            (output/"selection.json").write_text("{}")
            with self.assertRaises((StitchingError,KeyError)):run_mapping(video,output,config)

    def test_crop_is_explicit_and_original_to_working_coordinates_include_its_offset(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"test.avi";self.video(path,self.images)
            rows=list(sample_video(path,SelectionConfig(sample_seconds=.1,max_width=350,crop_top_fraction=.2)))
            meta=rows[0][1]
            self.assertEqual(meta["original_size"],[700,450])
            self.assertEqual(meta["crop_rect_source"],[0,90,700,360])
            self.assertEqual(rows[0][0].shape,(180,350,3))
            np.testing.assert_allclose(meta["source_to_work"],[[.5,0,-.25],[0,.5,-45.25],[0,0,1]])

    def test_static_clip_is_rejected_and_rejection_is_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);video=root/"static.avi";output=root/"map"
            self.video(video,[self.images[0]]*3)
            config=SelectionConfig(sample_seconds=.1)
            summary=run_mapping(video,output,config)
            self.assertEqual(summary["status"],"rejected")
            self.assertEqual(summary["selection"]["selected"],1)
            self.assertFalse((output/"mosaic.png").exists())
            self.assertEqual(run_mapping(video,output,config),summary)
            saved=json.loads((output/"rejected.json").read_text())
            self.assertIn("Weniger als zwei",saved["reason"])
