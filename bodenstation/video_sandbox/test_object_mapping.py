import json
from pathlib import Path
import shutil
import tempfile
import unittest

import cv2
import numpy as np

from object_mapping import (ObjectRegistry,detect_color_targets,load_bundle,map_detections,validate_profile)
from object_map_fixture import create_fixture_bundle,evaluate_objects
from run_object_map import BASE,analyze_bundle,export_result,verify_result
from run_stitching import write_manifest


def profile():
    return json.loads((BASE/"profiles/map_colors.json").read_text())


def observation(image,x,y=50.,class_id="blue_target",area=100.,suffix="0"):
    return dict(observation_id=f"I{image}-{suffix}",image_id=image,source_frame_index=image,
        class_id=class_id,class_label=class_id,map_point=[float(x),float(y)],map_area=float(area))


class ColorDetectionTests(unittest.TestCase):
    def test_dark_saturated_blue_is_detected_using_hsv_value_and_achromatic_background_is_not(self):
        image = np.full((120,180,3),100,np.uint8)
        cv2.circle(image,(50,60),10,(70,0,0),-1)
        cv2.circle(image,(120,60),10,(255,255,255),-1)
        detections,_,_ = detect_color_targets(image,profile())
        self.assertEqual(len(detections),1)
        self.assertEqual(detections[0]["class_id"],"blue_target")
        np.testing.assert_allclose(detections[0]["point"],[50,60],atol=.3)

    def test_red_hue_wrap_is_supported_and_yellow_is_not_a_target(self):
        hsv = np.zeros((130,230,3),np.uint8)
        hsv[:,:,2] = 80
        for x,hue in [(40,2),(110,178),(185,30)]:
            cv2.circle(hsv,(x,65),10,(hue,230,220),-1)
        detections,_,_ = detect_color_targets(cv2.cvtColor(hsv,cv2.COLOR_HSV2BGR),profile())
        self.assertEqual([d["class_id"] for d in detections],["red_target"]*2)

    def test_cut_border_targets_and_elongated_blue_regions_are_rejected(self):
        image = np.full((130,220,3),90,np.uint8)
        cv2.circle(image,(2,45),12,(230,50,10),-1)
        cv2.rectangle(image,(50,80),(190,87),(230,50,10),-1)
        detections,_,rejected = detect_color_targets(image,profile())
        self.assertFalse(detections)
        self.assertTrue({"image_border","aspect"}.issubset({r["reason"] for r in rejected}))

    def test_overlapping_class_ranges_invalid_profiles_and_boolean_thresholds_are_rejected(self):
        invalid = []
        p=profile();p["classes"][1]["hsv_ranges"]=p["classes"][0]["hsv_ranges"];invalid.append(p)
        p=profile();p["association"]["min_views"]=True;invalid.append(p)
        p=profile();p["classes"][0]["min_area"]=float("nan");invalid.append(p)
        p=profile();p["classes"][0]["hsv_ranges"][0][0][0]=True;invalid.append(p)
        for p in invalid:
            with self.assertRaises(ValueError):validate_profile(p)

    def test_centroid_is_mapped_with_the_matching_working_image_matrix_and_valid_mask(self):
        image=np.full((120,180,3),100,np.uint8);cv2.circle(image,(50,60),10,(220,50,10),-1)
        detections,_,_=detect_color_targets(image,profile())
        matrix=np.array([[1.,0,100],[0,1.,20],[0,0,1.]])
        mask=np.full((200,300),255,np.uint8)
        obs,_=map_detections(detections,dict(image_id=2,source_frame_index=120),matrix,mask)
        np.testing.assert_allclose(obs[0]["map_point"],[150,80],atol=.3)
        self.assertEqual(obs[0]["source_frame_index"],120)
        self.assertFalse(obs[0]["semantic_class_verified"])
        mask[:]=0
        obs,rejected=map_detections(detections,dict(image_id=2,source_frame_index=120),matrix,mask)
        self.assertFalse(obs)
        self.assertEqual(rejected[0]["reason"],"outside_valid_map")


class ObjectAssociationTests(unittest.TestCase):
    def registry(self):return ObjectRegistry(profile()["association"])

    def test_repeated_views_form_one_object_and_single_view_candidates_remain_tentative(self):
        registry=self.registry()
        for index,x in enumerate([40.,41.,39.]):registry.add_frame(index,[observation(index,x)])
        registry.add_frame(3,[observation(3,140.)])
        objects=registry.objects()
        self.assertEqual(len(objects),2)
        self.assertEqual((objects[0]["status"],objects[0]["views"]),("confirmed",3))
        self.assertEqual(objects[1]["status"],"tentative")

    def test_close_same_color_targets_stay_separate_and_different_colors_do_not_merge(self):
        registry=self.registry()
        for image in range(3):
            registry.add_frame(image,[observation(image,40.,suffix="a"),observation(image,49.,suffix="b"),
                observation(image,40.,class_id="red_target",suffix="r")])
        self.assertEqual(len(registry.objects()),3)
        self.assertTrue(all(o["views"]==3 for o in registry.objects()))

    def test_equidistant_observation_is_retained_without_a_guessed_identity(self):
        registry=self.registry()
        registry.add_frame(0,[observation(0,40.,suffix="a"),observation(0,50.,suffix="b")])
        registry.add_frame(1,[observation(1,45.)])
        self.assertIsNone(registry.observations[-1]["object_id"])
        self.assertEqual(registry.observations[-1]["association"],"ambiguous")
        self.assertTrue(all(o["views"]==1 for o in registry.objects()))

    def test_two_competing_observations_cannot_double_count_the_same_object_in_one_image(self):
        registry=self.registry();registry.add_frame(0,[observation(0,40.)])
        registry.add_frame(1,[observation(1,40.,suffix="a"),observation(1,40.5,suffix="b")])
        self.assertEqual(registry.objects()[0]["views"],1)
        self.assertEqual(sum(o["object_id"] is None for o in registry.observations),2)

    def test_repeat_images_or_observation_ids_cannot_inflate_confirmation(self):
        registry=self.registry();registry.add_frame(0,[observation(0,40.)])
        with self.assertRaises(ValueError):registry.add_frame(0,[observation(0,40.)])
        duplicate=observation(1,40.);duplicate["observation_id"]=registry.observations[0]["observation_id"]
        with self.assertRaises(ValueError):registry.add_frame(1,[duplicate])
        duplicate=observation(1,40.);duplicate["source_frame_index"]=0
        with self.assertRaises(ValueError):registry.add_frame(1,[duplicate])
        self.assertEqual(registry.objects()[0]["status"],"tentative")

    def test_anchor_gate_prevents_chained_drift_and_area_change_prevents_wrong_merge(self):
        options=profile()["association"];options["radius_px"]=10.
        registry=ObjectRegistry(options)
        for image,x in enumerate([0.,8.,12.]):registry.add_frame(image,[observation(image,x)])
        self.assertEqual([o["views"] for o in registry.objects()],[2,1])
        registry.add_frame(3,[observation(3,0.,area=1000.)])
        self.assertEqual(len(registry.objects()),3)


class ObjectMapIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv2.setNumThreads(1)
        cls.temp=tempfile.TemporaryDirectory(prefix="object_map_tests_")
        cls.directory=Path(cls.temp.name)/"map"
        cls.truth=create_fixture_bundle(cls.directory)
        cls.bundle=load_bundle(cls.directory)

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def test_full_controlled_plane_maps_five_targets_without_duplicate_confirmed_objects(self):
        registry,_,rejections=analyze_bundle(self.bundle,profile())
        report=evaluate_objects(registry.objects(),self.truth)
        self.assertEqual(report["confirmed_objects"],5)
        self.assertLess(report["max_position_error_px"],6.)
        self.assertEqual(len(registry.observations),19)
        self.assertEqual(sum(o["status"]=="tentative" for o in registry.objects()),1)
        self.assertTrue({"aspect","image_border"}.issubset({r["reason"] for r in rejections}))
        other,_,_=analyze_bundle(self.bundle,profile())
        self.assertEqual(registry.objects(),other.objects())

    def test_result_exports_and_integrity_reject_modified_artifacts_or_parameters(self):
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)
            provenance=dict(map_manifest_sha256=self.bundle.manifest_sha256,profile_sha256="test")
            summary=export_result(self.bundle,profile(),output,provenance,self.truth)
            self.assertEqual(verify_result(output,provenance)["confirmed_objects"],5)
            with self.assertRaises(ValueError):verify_result(output,dict(provenance,profile_sha256="other"))
            (output/"objects.csv").write_text("changed")
            with self.assertRaises(ValueError):verify_result(output,provenance)

    def test_bundle_tampering_and_inconsistent_original_vs_working_coordinates_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            target=Path(temp)/"copy";shutil.copytree(self.directory,target)
            path=target/"transforms.json";data=json.loads(path.read_text())
            data["frames"][0]["source_frame_to_map"][0][2]+=20
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):load_bundle(target)
            write_manifest(target)
            with self.assertRaisesRegex(ValueError,"[Kk]oordinaten"):load_bundle(target)
