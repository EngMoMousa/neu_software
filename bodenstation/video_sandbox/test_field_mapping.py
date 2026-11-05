import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest

import cv2
import numpy as np

from field_mapping import FieldMapConfig,FieldMapEngine,FieldMapWorker
from run_field_mapping_demo import make_scene,validate_result
from run_stitching import BASE


def profile():return json.loads((BASE/"profiles/field_blue.json").read_text())


class FieldMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv2.setNumThreads(1)
        cls.images,cls.truth=make_scene()

    def engine(self,config=None):return FieldMapEngine(profile(),config)

    def test_late_target_is_placed_relative_to_start_and_persists_after_return(self):
        engine=self.engine()
        for index,image in enumerate(self.images):
            engine.process(image,"controlled-stream",index*30,float(index),"synthetic_field_scene")
            if index==0:
                self.assertEqual(len(engine.snapshot()["objects"]),1)
                self.assertIsNone(engine.snapshot()["objects"][0]["relative_point"])
                engine.set_origin(self.truth["origin_first_image"])
        result=validate_result(engine,self.truth)
        self.assertTrue(result["passed"])
        self.assertLess(result["max_error_px"],2.)
        self.assertEqual(len(engine.registry.observations),6)
        self.assertFalse(engine.snapshot()["field_boundary_verified"])

    def test_origin_coordinates_survive_canvas_growth_leftwards_and_origin_can_be_changed(self):
        engine=self.engine();engine.process(self.images[0],"test",0,0.)
        engine.set_origin([100.,100.]);first=engine.objects()[0]
        origin_before=engine.snapshot()["origin_canvas"]
        engine.process(self.images[1],"test",30,1.)
        after=engine.objects()[0]
        self.assertNotEqual(engine.snapshot()["origin_canvas"],origin_before)
        np.testing.assert_allclose(after["relative_point"],first["relative_point"],atol=1.)
        self.assertEqual(first["object_id"],after["object_id"])
        matrices=[m.copy() for m in engine.anchor_transforms]
        old=np.array(after["relative_point"])
        engine.set_origin([120.,110.])
        np.testing.assert_allclose(engine.objects()[0]["relative_point"],old+[-20,10])
        for a,b in zip(matrices,engine.anchor_transforms):np.testing.assert_array_equal(a,b)
        with self.assertRaises(ValueError):engine.set_origin([-1.,20.])

    def test_uniform_floor_with_only_a_blue_target_does_not_define_ground_motion(self):
        image=np.full((360,500,3),100,np.uint8)
        cv2.circle(image,(250,180),65,(220,65,20),-1)
        engine=self.engine(FieldMapConfig(min_sharpness=.01));row=engine.process(image,"floor",0,0.)
        self.assertEqual(row["decision"],"insufficient_ground_features")
        self.assertIsNone(engine.snapshot()["image"])
        self.assertFalse(engine.objects())

    def test_failed_registration_keeps_old_map_and_objects_and_reconnect_does_not_merge_streams(self):
        engine=self.engine();engine.process(self.images[0],"old",0,0.);engine.set_origin([100,100])
        before=engine.snapshot()
        before_mosaic=engine.result.image.copy()
        rng=np.random.default_rng(44)
        cut=cv2.GaussianBlur(rng.integers(30,220,(360,500,3),dtype=np.uint8),(3,3),0)
        result=engine.process(cut,"old",30,1.)
        self.assertEqual(result["decision"],"registration_rejected")
        self.assertFalse(engine.snapshot()["current_registered"])
        self.assertEqual(engine.objects(),before["objects"])
        np.testing.assert_array_equal(engine.result.image,before_mosaic)
        self.assertEqual(engine.process(self.images[1],"new",0,0.)["decision"],"stream_changed")
        self.assertEqual(engine.stream_id,"old")
        self.assertEqual(engine.origin,[100.,100.])
        self.assertEqual(len(engine.images),1)

    def test_limits_and_invalid_source_order_are_explicit(self):
        engine=self.engine(FieldMapConfig(max_keyframes=2))
        for index in range(2):engine.process(self.images[index],"test",index,float(index))
        result=engine.process(self.images[3],"test",3,3.)
        self.assertEqual(result["decision"],"keyframe_limit")
        self.assertEqual(len(engine.images),2)
        with self.assertRaises(ValueError):engine.process(self.images[0],"test",3,3.)
        for changes in [dict(sample_seconds=True),dict(max_keyframes=31),dict(max_canvas_pixels=True),dict(min_new_fraction=2.)]:
            with self.assertRaises(ValueError):FieldMapConfig(**changes)

    def test_nonkeyframe_sightings_count_without_repeatedly_expanding_the_map(self):
        engine=self.engine()
        for index in range(3):engine.process(self.images[0],"test",index,float(index))
        self.assertEqual(len(engine.images),1)
        self.assertEqual(engine.objects()[0]["views"],3)
        self.assertEqual(engine.objects()[0]["status"],"confirmed")

    def test_export_has_relative_positions_and_observed_contours_without_gps_claim(self):
        engine=self.engine();engine.process(self.images[0],"test",0,0.);engine.set_origin([100.,100.])
        engine.process(self.images[1],"test",1,1.)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"result";engine.export(path)
            summary=json.loads((path/"summary.json").read_text())
            self.assertFalse(summary["georeferenced"])
            self.assertEqual(summary["origin_anchor"],[100.,100.])
            contours=json.loads((path/"coverage_contours.json").read_text())
            self.assertEqual(contours["kind"],"observed_image_coverage_only")
            self.assertFalse(contours["field_boundary_verified"])
            self.assertTrue(contours["contours"])
            transforms=json.loads((path/"transforms.json").read_text())
            self.assertEqual(len(transforms["frames"]),2)
            self.assertIn("x_relative_px",(path/"objects.csv").read_text())
            with self.assertRaises(ValueError):engine.export(path)


class FieldWorkerTests(unittest.TestCase):
    def test_worker_replaces_backlog_without_blocking_camera_and_closes_cleanly(self):
        entered=threading.Event();release=threading.Event();seen=[]
        class SlowEngine:
            def process(self,*packet):
                seen.append(packet[2]);entered.set();release.wait(3)
                return dict(reason="test",decision="registered")
            def snapshot(self):return dict(keyframes=1,objects=[],origin_anchor=None,source_frame_index=seen[-1])
        worker=FieldMapWorker(profile(),FieldMapConfig(sample_seconds=.01),engine_factory=SlowEngine)
        worker.enabled=True
        def packet(index):return SimpleNamespace(frame=np.zeros((40,50,3),np.uint8),stream_id="test",frame_index=index,media_time_seconds=float(index),source_kind="synthetic")
        try:
            worker.submit(packet(0));self.assertTrue(entered.wait(2))
            started=time.monotonic()
            for index in range(1,21):worker.submit(packet(index))
            self.assertLess(time.monotonic()-started,.1)
            self.assertGreaterEqual(worker.replaced,19)
            release.set();deadline=time.monotonic()+3
            while len(seen)<2 and time.monotonic()<deadline:time.sleep(.01)
            self.assertEqual(seen,[0,20])
        finally:release.set();worker.close()
        self.assertFalse(worker.thread.is_alive())

    def test_paused_worker_does_not_collect_images(self):
        worker=FieldMapWorker(profile())
        try:
            packet=SimpleNamespace(frame=np.zeros((40,50,3),np.uint8),stream_id="test",frame_index=0,media_time_seconds=0.,source_kind="synthetic")
            self.assertFalse(worker.submit(packet));self.assertIsNone(worker.pending)
        finally:worker.close()


class FieldLiveUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app=QApplication.instance() or QApplication([])

    def test_video_keeps_advancing_while_mapping_thread_is_busy(self):
        from live_field_mapping import FieldMappingLiveWidget
        from live_frame_bridge import LatestFrames,LivePacket
        from run_live_analysis import sandbox_args
        entered=threading.Event();release=threading.Event()
        class SlowEngine:
            def process(self,*args):entered.set();release.wait(3);return dict(reason="test",decision="registered")
            def snapshot(self):return dict(keyframes=0,objects=[],origin_anchor=None,source_frame_index=0,
                image=None,status="waiting",message="test",samples=0,covered_pixels=0)
        factory=lambda p,diagnostics:FieldMapWorker(p,FieldMapConfig(sample_seconds=.01),engine_factory=SlowEngine)
        widget=FieldMappingLiveWidget(sandbox_args(BASE/"profiles/live_white.json"),LatestFrames(input_mode="jetson-webrtc"),worker_factory=factory)
        widget.field_worker.enabled=True
        try:
            for index in range(15):
                image=np.full((360,500,3),40+index,np.uint8)
                packet=LivePacket(image,"synthetic-camera",index,float(index),None,time.monotonic(),"",None,source_kind="synthetic_field_scene")
                widget.consume(packet)
            self.assertTrue(entered.wait(1))
            self.assertEqual(widget.current_frame_index,14)
            self.assertEqual(widget.processed_total,15)
            self.assertEqual(widget.current_canvas_frame[0,0,0],54)
            self.assertIsNone(widget.field_worker.snapshot())
        finally:release.set();widget.close();self.app.processEvents()

    def test_operator_can_choose_ground_origin_by_map_click_and_export_it(self):
        from PySide6.QtCore import QPointF,Qt
        from PySide6.QtTest import QTest
        from live_field_mapping import FieldMappingLiveWidget
        from live_frame_bridge import LatestFrames,LivePacket
        from run_live_analysis import sandbox_args
        widget=FieldMappingLiveWidget(sandbox_args(BASE/"profiles/live_white.json"),LatestFrames(input_mode="jetson-webrtc"))
        widget.show();self.app.processEvents();widget.field_worker.enabled=True
        image=make_scene()[0][0]
        packet=LivePacket(image,"synthetic-origin",0,0.,None,time.monotonic(),"",None,source_kind="synthetic_field_scene")
        try:
            widget.consume(packet)
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                self.app.processEvents();widget.poll_field()
                if widget.field_snapshot and widget.field_snapshot["keyframes"]:break
                time.sleep(.005)
            self.assertIsNotNone(widget.field_snapshot)
            widget.field_origin_button.click()
            point=widget.field_map_view.mapFromScene(QPointF(150.,170.))
            QTest.mouseClick(widget.field_map_view.viewport(),Qt.LeftButton,pos=point)
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                self.app.processEvents();widget.poll_field()
                if widget.field_snapshot["origin_anchor"] is not None:break
                time.sleep(.005)
            np.testing.assert_allclose(widget.field_snapshot["origin_anchor"],[150.,170.],atol=2.)
            self.assertFalse(widget.field_origin_button.isChecked())
            with tempfile.TemporaryDirectory() as directory:
                output=Path(directory)/"origin_export";widget.export_field(str(output))
                deadline=time.monotonic()+3
                while time.monotonic()<deadline and not (output/"manifest.json").exists():
                    self.app.processEvents();widget.poll_field();time.sleep(.005)
                saved=json.loads((output/"summary.json").read_text())
                np.testing.assert_allclose(saved["origin_anchor"],[150.,170.],atol=2.)
            widget.field_worker.command("reset")
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                self.app.processEvents();widget.poll_field()
                if widget.field_snapshot["keyframes"]==0:break
                time.sleep(.005)
            self.assertEqual(widget.field_table.rowCount(),0)
            self.assertEqual(len(widget.field_map_view.scene().items()),0)
        finally:widget.close();self.app.processEvents()
