import copy
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np

from map_quality import (draw_quality_map,draw_reference_crops,evaluate_references,
                         mapped_tolerance,validate_references)
from object_mapping import load_bundle
from run_map_quality import BASE,export_quality,quality_provenance,verify_quality


def fixture():
    image=np.full((120,160,3),80,np.uint8)
    frames=[]
    for index,(x,y) in enumerate([(0,0),(20,5),(40,-5)]):
        frames.append(dict(image=image.copy(),matrix=np.array([[1.,0,x],[0,1.,y],[0,0,1.]]),
            metadata=dict(image_id=index,source_frame_index=index*10,working_size=[160,120],
                          working_bgr_sha256=hashlib.sha256(image.tobytes()).hexdigest())))
    bundle=SimpleNamespace(image=np.full((140,200,3),80,np.uint8),frames=frames,manifest_sha256="b"*64,
                           summary=dict(provenance=dict(video_sha256="a"*64)))
    refs=dict(schema_version=1,coordinate_space="working_image_pixels",video_sha256="a"*64,
        reference_id="known_plane",annotation_method="independently specified synthetic geometry",marking_tolerance_px=2.,
        frames={str(f['metadata']['source_frame_index']):{k:f['metadata'][k] for k in ['working_size','working_bgr_sha256']} for f in frames},
        landmarks=[dict(landmark_id="G1",label="Known synthetic ground point",surface="ground",observations=[
            dict(source_frame_index=i*10,point=[80.-x,60.-y]) for i,(x,y) in enumerate([(0,0),(20,5),(40,-5)])]),
            dict(landmark_id="E1",label="Injected depth-like displacement",surface="elevated",observations=[
            dict(source_frame_index=i*10,point=[80.-x+i*10,60.-y]) for i,(x,y) in enumerate([(0,0),(20,5),(40,-5)])])])
    return bundle,refs


class MapQualityTests(unittest.TestCase):
    def test_known_geometry_reports_zero_ground_gap_and_separate_elevated_disagreement(self):
        bundle,refs=fixture()
        report=evaluate_references(bundle,refs)
        self.assertEqual(report['groups']['ground']['max_gap_px'],0.)
        self.assertEqual(report['groups']['ground']['pair_comparisons'],3)
        self.assertEqual(report['groups']['elevated']['max_gap_px'],20.)
        self.assertEqual(report['groups']['elevated']['pairs_above_declared_tolerance'],3)
        self.assertFalse(report['georeferenced'])
        self.assertEqual(report['status'],'image_consistency_only')

    def test_injected_error_is_measured_without_refitting_or_modifying_transforms(self):
        bundle,refs=fixture()
        matrices=[f['matrix'].copy() for f in bundle.frames]
        refs['landmarks'][0]['observations'][-1]['point'][0]+=10
        report=evaluate_references(bundle,refs)
        self.assertEqual(report['groups']['ground']['max_gap_px'],10.)
        self.assertEqual(report['landmarks'][0]['long_baseline_source_frames'],[0,20])
        self.assertEqual(report['landmarks'][0]['long_baseline_gap_px'],10.)
        for frame,matrix in zip(bundle.frames,matrices):np.testing.assert_array_equal(frame['matrix'],matrix)

    def test_declared_tolerance_maps_with_geometry_and_is_not_an_accuracy_claim(self):
        self.assertAlmostEqual(mapped_tolerance(np.eye(3),[50.,50.],2.),np.sqrt(8))
        self.assertAlmostEqual(mapped_tolerance(np.diag([2.,3.,1.]),[50.,50.],2.),np.sqrt(52))
        bundle,refs=fixture();refs['landmarks'][0]['observations'][-1]['point'][0]+=4
        report=evaluate_references(bundle,refs)
        self.assertEqual(report['groups']['ground']['max_gap_px'],4.)
        self.assertEqual(report['groups']['ground']['pairs_above_declared_tolerance'],0)
        self.assertIn('not an empirical confidence interval',report['tolerance_definition'])

    def test_reference_binding_rejects_other_video_resolution_pixels_and_missing_frame(self):
        bundle,refs=fixture()
        invalid=[]
        data=copy.deepcopy(refs);data['video_sha256']='c'*64;invalid.append(data)
        data=copy.deepcopy(refs);data['frames']['0']['working_size']=[320,240];invalid.append(data)
        data=copy.deepcopy(refs);data['frames']['0']['working_bgr_sha256']='c'*64;invalid.append(data)
        data=copy.deepcopy(refs);data['landmarks'][0]['observations'][0]['source_frame_index']=42;invalid.append(data)
        for data in invalid:
            with self.assertRaises(ValueError):validate_references(data,bundle)

    def test_bad_points_duplicates_and_invalid_tolerance_are_rejected(self):
        bundle,refs=fixture();invalid=[]
        for point in [[float('nan'),50.],[True,50.],[-1.,50.],[160.,50.]]:
            data=copy.deepcopy(refs);data['landmarks'][0]['observations'][0]['point']=point;invalid.append(data)
        data=copy.deepcopy(refs);data['landmarks'][0]['observations'][1]['source_frame_index']=0;invalid.append(data)
        data=copy.deepcopy(refs);data['landmarks'][1]['landmark_id']='G1';invalid.append(data)
        for tolerance in [True,0.,float('inf')]:
            data=copy.deepcopy(refs);data['marking_tolerance_px']=tolerance;invalid.append(data)
        data=copy.deepcopy(refs);data['schema_version']=True;invalid.append(data)
        for data in invalid:
            with self.assertRaises(ValueError):validate_references(data,bundle)

    def test_empty_surface_group_is_explicit_instead_of_fake_zero_error(self):
        bundle,refs=fixture();refs['landmarks']=refs['landmarks'][:1]
        report=evaluate_references(bundle,refs)
        self.assertEqual(report['groups']['elevated']['pair_comparisons'],0)
        self.assertIsNone(report['groups']['elevated']['median_gap_px'])
        self.assertIsNone(report['groups']['elevated']['max_gap_px'])

    def test_previews_retain_input_images_and_handle_edge_points(self):
        bundle,refs=fixture();before=bundle.image.copy()
        refs['landmarks'][0]['observations'][0]['point']=[0.,0.]
        report=evaluate_references(bundle,refs)
        self.assertEqual(draw_quality_map(bundle,report).shape,bundle.image.shape)
        self.assertEqual(draw_reference_crops(bundle,report).shape,(400,900,3))
        np.testing.assert_array_equal(bundle.image,before)

    def test_exports_replay_byte_identically_and_reject_changed_inputs_or_artifacts(self):
        bundle,refs=fixture()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);reference=root/'refs.json';reference.write_text(json.dumps(refs))
            a,b=root/'a',root/'b'
            export_quality(bundle,reference,a);export_quality(bundle,reference,b)
            files=[p.name for p in a.iterdir() if p.name!='manifest.json']
            for name in files:self.assertEqual((a/name).read_bytes(),(b/name).read_bytes())
            provenance=quality_provenance(bundle,reference)
            self.assertEqual(verify_quality(a,provenance)['landmarks'],2)
            with self.assertRaises(ValueError):verify_quality(a,dict(provenance,references_sha256='other'))
            (a/'pairs.csv').write_text('modified')
            with self.assertRaises(ValueError):verify_quality(a,provenance)

    def test_real_raw_image_annotations_bind_to_the_stored_parking_frames(self):
        bundle=load_bundle(BASE/'test_results/video_mapping_parking_49817')
        refs=json.loads((BASE/'testdata/map_references/parking_49817_v1.json').read_text())
        report=evaluate_references(bundle,refs)
        self.assertEqual(len(report['landmarks']),7)
        self.assertEqual(sum(len(l['observations']) for l in report['landmarks']),20)
        self.assertEqual(report['groups']['ground']['landmarks'],5)
        self.assertEqual(report['groups']['elevated']['landmarks'],2)
        self.assertFalse(report['georeferenced'])
