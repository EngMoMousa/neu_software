"""Incremental planar mapping in stable anchor coordinates, independent of the video UI."""

from dataclasses import asdict,dataclass
import copy
import csv
import hashlib
import json
from pathlib import Path
import threading
import time

import cv2
import numpy as np

from object_mapping import ObjectRegistry,detect_color_targets,validate_profile
from run_stitching import save_image,write_manifest
from stitching import (StitchingConfig,StitchingError,compose,corners,estimate_pair,
                       project_points,validate_image)
from video_keyframes import pair_novelty


@dataclass(frozen=True)
class FieldMapConfig:
    sample_seconds: float = .75
    max_width: int = 640
    max_keyframes: int = 24
    max_samples: int = 600
    min_sharpness: float = 12.
    min_new_fraction: float = .08
    min_motion_fraction: float = .06
    max_canvas_pixels: int = 4_000_000

    def __post_init__(self):
        for name in ("sample_seconds","min_sharpness","min_new_fraction","min_motion_fraction"):
            value=getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not np.isfinite(value) or value<=0:
                raise ValueError("Ungueltige Kartierungsoption: "+name)
        for name,low,high in (("max_width",160,960),("max_keyframes",2,30),
                              ("max_samples",2,3000),("max_canvas_pixels",10000,12_000_000)):
            value=getattr(self,name)
            if type(value) is not int or not low<=value<=high:
                raise ValueError("Ungueltige Kartierungsgrenze: "+name)
        if max(self.min_new_fraction,self.min_motion_fraction)>=1:
            raise ValueError("Bewegungsanteile muessen kleiner als eins sein.")


def relative_points(points,origin):
    points=np.asarray(points,float)
    return (points-np.asarray(origin))*np.array([1.,-1.])


class FieldMapEngine:
    def __init__(self,profile,config=None):
        self.profile=copy.deepcopy(validate_profile(profile))
        self.config=config or FieldMapConfig()
        self.stitching_config=StitchingConfig(feature_limit=2400,max_canvas_pixels=self.config.max_canvas_pixels)
        self.images=[];self.metadata=[];self.features=[];self.anchor_transforms=[]
        self.registry=ObjectRegistry(self.profile["association"])
        self.stream_id=None;self.last_frame_index=-1;self.last_time=-1.
        self.source_kind=None
        self.decisions=[];self.origin=None;self.result=None;self.revision=0
        self.status="waiting";self.message="Kartierung wartet auf ein geeignetes Startbild."
        self.current_footprint=None;self.current_registered=False

    def set_origin(self,point):
        value=np.asarray(point,float)
        if (not self.images or value.shape!=(2,) or not np.isfinite(value).all()
                or not 0<=value[0]<self.images[0].shape[1] or not 0<=value[1]<self.images[0].shape[0]):
            raise ValueError("Ursprung auf einer Bodenstelle innerhalb der ersten Aufnahme waehlen.")
        self.origin=value.tolist();self.revision+=1

    def record(self,decision,reason,**details):
        row=dict(source_frame_index=self.last_frame_index,source_time_seconds=self.last_time,
                 decision=decision,reason=reason,**details)
        self.decisions.append(row);self.status=decision;self.message=reason
        self.revision+=1
        return row

    def process(self,image,stream_id,frame_index,source_time,source_kind="unspecified_received_video"):
        validate_image(image)
        self.current_registered=False
        if not isinstance(stream_id,str) or not stream_id:
            raise ValueError("Streamkennung fehlt.")
        if self.stream_id is not None and stream_id!=self.stream_id:
            self.status="stream_changed";self.message="Neuer Kamerastream: Karte gespeichert lassen und neue Kartierung starten."
            self.revision+=1
            return dict(decision="stream_changed",reason=self.message)
        if (type(frame_index) is not int or frame_index<=self.last_frame_index
                or isinstance(source_time,bool) or not isinstance(source_time,(int,float))
                or not np.isfinite(source_time) or source_time<0 or source_time<=self.last_time):
            raise ValueError("Kartierung braucht neue aufsteigende Quellframes und Zeiten.")
        if len(self.decisions)>=self.config.max_samples:
            self.status="sample_limit";self.message="Pruefbildlimit erreicht. Karte exportieren; neue Teilkarte starten."
            self.revision+=1
            return dict(decision=self.status,reason=self.message)
        self.stream_id=stream_id;self.source_kind=source_kind;self.last_frame_index=frame_index;self.last_time=float(source_time)
        h,w=image.shape[:2];scale=min(1.,self.config.max_width/w)
        ww,hh=round(w*scale),round(h*scale)
        work=cv2.resize(image,(ww,hh),interpolation=cv2.INTER_AREA) if scale<1 else image.copy()
        sx,sy=ww/w,hh/h
        metadata=dict(image_id=len(self.images),source_frame_index=frame_index,video_time_seconds=float(source_time),
                      source_kind=source_kind,
                      original_size=[w,h],working_size=[ww,hh],
                      source_to_work=[[sx,0,(sx-1)/2],[0,sy,(sy-1)/2],[0,0,1.]],
                      working_bgr_sha256=hashlib.sha256(work.tobytes()).hexdigest())
        gray=cv2.cvtColor(work,cv2.COLOR_BGR2GRAY)
        sharpness=float(cv2.Laplacian(gray,cv2.CV_64F).var())
        if sharpness<self.config.min_sharpness:
            return self.record("low_sharpness","Zu wenig Bildschaerfe fuer eine neue Kartenzuordnung.",sharpness=sharpness)
        detections,masks,_=detect_color_targets(work,self.profile)
        # Colored targets must not become the ground-motion reference.
        excluded=np.zeros(work.shape[:2],np.uint8)
        for mask in masks.values():excluded|=mask
        excluded=cv2.dilate(excluded,np.ones((13,13),np.uint8))
        feature_mask=cv2.bitwise_not(excluded)
        feature_mask[:5]=0;feature_mask[-5:]=0;feature_mask[:,:5]=0;feature_mask[:,-5:]=0
        features=cv2.SIFT_create(nfeatures=self.stitching_config.feature_limit).detectAndCompute(gray,feature_mask)
        if features[1] is None or len(features[0])<self.stitching_config.min_matches:
            return self.record("insufficient_ground_features","Zu wenige Bodenmerkmale ausserhalb der Farbziele. Strukturierte Bodenflaeche aufnehmen.",features=len(features[0]))
        pair=None;reference=None;matrix=np.eye(3);novelty=None
        if self.images:
            # Keep current anchor stable; allow a limited return to older views.
            options=list(dict.fromkeys([len(self.images)-1,0,len(self.images)//2]))
            failure=None
            for index in options:
                try:
                    candidate=estimate_pair(work,self.images[index],self.stitching_config,
                                            features,self.features[index],frame_index%10000)
                except StitchingError as exc:
                    failure=exc
                    continue
                pair=candidate;reference=index
                matrix=self.anchor_transforms[index]@pair.homography
                break
            if pair is None:
                return self.record("registration_rejected","Keine verlaessliche Bild-zu-Karte-Zuordnung; bisherige Karte bleibt erhalten.",
                                   details=failure.details if failure else {})
            novelty=pair_novelty(pair.homography,work.shape,self.images[reference].shape)
            is_keyframe=(novelty["new_fraction"]>=self.config.min_new_fraction
                         or novelty["corner_motion_fraction"]>=self.config.min_motion_fraction)
            if not is_keyframe:
                for detection in detections:
                    point=project_points(self.result.anchor_to_map@matrix,[detection["point"]])[0]
                    x,y=np.rint(point).astype(int)
                    height,width=self.result.coverage.shape
                    if not (0<=x<width and 0<=y<height and self.result.coverage[y,x]>0):
                        is_keyframe=True
                        break
        else:
            is_keyframe=True
        if is_keyframe and len(self.images)>=self.config.max_keyframes:
            return self.record("keyframe_limit","Kartenlimit erreicht. Diese neue Aufnahme wird nicht angefuegt; Teilkarte exportieren.")
        # Validate the prospective canvas before accepting geometry or objects.
        if is_keyframe:
            try:
                result=compose(self.images+[work],self.anchor_transforms+[matrix],self.stitching_config)
            except StitchingError as exc:
                return self.record("geometry_rejected",str(exc),details=exc.details)
        else:
            result=self.result
        candidate_id=len(self.decisions)
        observations=[]
        for index,detection in enumerate(detections):
            point=project_points(matrix,[detection["point"]])[0]
            polygon=project_points(matrix,detection["contour"].reshape(-1,2)).astype(np.float32)
            observations.append(dict(observation_id=f"F{frame_index}-D{index}",image_id=candidate_id,
                source_frame_index=frame_index,class_id=detection["class_id"],class_label=detection["class_label"],
                working_point=detection["point"],working_bbox=detection["bbox"],map_point=point.tolist(),
                map_area=float(cv2.contourArea(polygon)),working_area=detection["area"],
                source_time_seconds=float(source_time),measurement_point_kind="color_contour_centroid",semantic_class_verified=False))
        self.registry.add_frame(candidate_id,observations)
        if is_keyframe:
            self.images.append(work);self.metadata.append(metadata);self.features.append(features)
            self.anchor_transforms.append(matrix);self.result=result
        self.current_registered=True
        self.current_footprint=project_points(matrix,corners(work.shape)).tolist()
        return self.record("keyframe" if is_keyframe else "registered_sample",
            "Karte erweitert." if is_keyframe else "Neue Beobachtung auf vorhandene Karte bezogen.",
            detections=len(detections),reference_keyframe=reference,sharpness=sharpness,
            registration=pair.diagnostics if pair else None,novelty=novelty)

    def objects(self):
        objects=copy.deepcopy(self.registry.objects())
        for obj in objects:
            obj["anchor_point"]=obj.pop("map_point")
            obj["sample_ids"]=obj.pop("image_ids")
            obj["relative_point"]=relative_points([obj["anchor_point"]],self.origin)[0].tolist() if self.origin is not None else None
            obj["canvas_point"]=project_points(self.result.anchor_to_map,[obj["anchor_point"]])[0].tolist()
            seen=[o["source_time_seconds"] for o in self.registry.observations if o["object_id"]==obj["object_id"]]
            obj["last_seen_source_time"]=max(seen)
        return objects

    def coverage_contours(self):
        if self.result is None:return []
        mask=np.uint8(self.result.coverage>0)*255
        contours,hierarchy=cv2.findContours(mask,cv2.RETR_TREE,cv2.CHAIN_APPROX_SIMPLE)
        inverse=np.linalg.inv(self.result.anchor_to_map)
        rows=[]
        for index,contour in enumerate(contours):
            polygon=cv2.approxPolyDP(contour,1.,True).reshape(-1,2)
            anchor=project_points(inverse,polygon)
            rows.append(dict(contour_id=index,parent_id=int(hierarchy[0,index,3]),anchor_points=anchor.tolist(),
                relative_points=relative_points(anchor,self.origin).tolist() if self.origin is not None else None))
        return rows

    def snapshot(self):
        result=self.result
        objects=self.objects() if result is not None else []
        image=result.image.copy() if result is not None else None
        origin_canvas=None
        if image is not None:
            for contour in self.coverage_contours():
                points=project_points(result.anchor_to_map,contour["anchor_points"])
                cv2.polylines(image,[np.rint(points).astype(np.int32)],True,(90,200,90),1)
            if self.current_registered and self.current_footprint:
                points=project_points(result.anchor_to_map,self.current_footprint)
                cv2.polylines(image,[np.rint(points).astype(np.int32)],True,(255,200,0),2)
            for obj in objects:
                point=tuple(np.rint(obj["canvas_point"]).astype(int))
                color=(230,140,30) if obj["class_id"]=="blue_target" else (30,60,230)
                if obj["status"]!="confirmed":color=(150,150,150)
                cv2.circle(image,point,12,color,2,cv2.LINE_AA)
                text=obj["object_id"]+("?" if obj["status"]!="confirmed" else "")
                cv2.putText(image,text,(point[0]+12,point[1]-8),cv2.FONT_HERSHEY_SIMPLEX,.45,(0,0,0),3,cv2.LINE_AA)
                cv2.putText(image,text,(point[0]+12,point[1]-8),cv2.FONT_HERSHEY_SIMPLEX,.45,color,1,cv2.LINE_AA)
            if self.origin is not None:
                origin_canvas=project_points(result.anchor_to_map,[self.origin])[0].tolist()
                point=tuple(np.rint(origin_canvas).astype(int))
                cv2.drawMarker(image,point,(0,240,255),cv2.MARKER_CROSS,25,2)
                cv2.putText(image,"(0,0)",(point[0]+10,point[1]+22),cv2.FONT_HERSHEY_SIMPLEX,.55,(0,240,255),2)
        return dict(revision=self.revision,status=self.status,message=self.message,stream_id=self.stream_id,
            source_kind=self.source_kind,
            keyframes=len(self.images),samples=len(self.decisions),image=image,objects=objects,
            origin_anchor=copy.deepcopy(self.origin),origin_canvas=origin_canvas,
            canvas_to_anchor=np.linalg.inv(result.anchor_to_map).tolist() if result is not None else None,
            anchor_size=list(self.images[0].shape[1::-1]) if self.images else None,
            covered_pixels=int((result.coverage>0).sum()) if result is not None else 0,
            current_registered=self.current_registered,source_frame_index=self.last_frame_index,
            source_time_seconds=self.last_time,
            contour_kind="observed_image_coverage_only",field_boundary_verified=False,georeferenced=False,
            coordinate_space="anchor working pixels; relative x right, y up; orientation of first image",
            limitations="Planar development map. Color candidates, not verified bucket semantics. No metric/GPS scale, field boundary, 3D pose or flight control. Unsampled/rejected areas are not established as mapped.")

    def export(self,directory):
        directory=Path(directory)
        if directory.exists() and any(directory.iterdir()):
            raise ValueError("Neues leeres Exportverzeichnis waehlen.")
        if self.result is None:raise ValueError("Noch kein geeignetes Kartenbild vorhanden.")
        directory.mkdir(parents=True,exist_ok=True)
        snapshot=self.snapshot();snapshot.pop("image")
        snapshot.update(configuration=asdict(self.config),registration_configuration=asdict(self.stitching_config),
            source_capture_time_available=False,
            code_sha256={name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                         for name in ("field_mapping.py","object_mapping.py","stitching.py")})
        save_image(directory/"mosaic.png",self.result.image)
        save_image(directory/"object_map.png",self.snapshot()["image"])
        save_image(directory/"valid_mask.png",np.uint8(self.result.coverage>0)*255)
        save_image(directory/"coverage_count.png",self.result.coverage)
        frames=[]
        for i,(image,meta,matrix) in enumerate(zip(self.images,self.metadata,self.anchor_transforms)):
            save_image(directory/f"frame_{i:02d}.png",image)
            frames.append(dict(meta,working_frame_to_anchor=matrix.tolist(),working_frame_to_canvas=(self.result.anchor_to_map@matrix).tolist()))
        observations=copy.deepcopy(self.registry.observations)
        for obs in observations:
            obs["anchor_point"]=obs.pop("map_point")
            obs["sample_id"]=obs.pop("image_id")
            obs["relative_point"]=relative_points([obs["anchor_point"]],self.origin)[0].tolist() if self.origin is not None else None
        (directory/"summary.json").write_text(json.dumps(snapshot,indent=2)+"\n")
        (directory/"objects.json").write_text(json.dumps(dict(objects=snapshot["objects"],observations=observations,profile=self.profile),indent=2)+"\n")
        (directory/"transforms.json").write_text(json.dumps(dict(anchor_to_canvas=self.result.anchor_to_map.tolist(),origin_anchor=self.origin,frames=frames),indent=2)+"\n")
        (directory/"coverage_contours.json").write_text(json.dumps(dict(kind="observed_image_coverage_only",field_boundary_verified=False,
            units="anchor_pixels",origin_anchor=self.origin,contours=self.coverage_contours()),indent=2)+"\n")
        (directory/"decisions.json").write_text(json.dumps(self.decisions,indent=2)+"\n")
        with (directory/"objects.csv").open("w",newline="",encoding="utf-8") as file:
            fields=["object_id","class_id","status","x_relative_px","y_relative_px","views","last_seen_source_time","semantic_class_verified"]
            writer=csv.DictWriter(file,fieldnames=fields);writer.writeheader()
            for obj in snapshot["objects"]:
                values={k:obj[k] for k in fields if k in obj}
                point=obj["relative_point"]
                values.update(x_relative_px=point[0] if point else None,y_relative_px=point[1] if point else None)
                writer.writerow(values)
        write_manifest(directory)
        return directory


class FieldMapWorker:
    """One pending image, bounded work, no Qt objects and no processing in submit()."""
    def __init__(self,profile,config=None,diagnostics=None,engine_factory=None):
        self.profile=copy.deepcopy(profile);self.config=config or FieldMapConfig();self.diagnostics=diagnostics
        self.engine_factory=engine_factory or (lambda:FieldMapEngine(self.profile,self.config))
        self.condition=threading.Condition();self.pending=None;self.commands=[];self.stopping=False
        self.snapshot_value=None;self.last_submitted=None;self.replaced=0;self.events=[];self.enabled=False
        self.thread=threading.Thread(target=self.run,name="field-map-worker",daemon=True);self.thread.start()

    def submit(self,packet):
        if not self.enabled:return False
        stamp=(packet.stream_id,packet.media_time_seconds)
        with self.condition:
            if self.stopping:return False
            if self.last_submitted and stamp[0]==self.last_submitted[0] and stamp[1]-self.last_submitted[1]<self.config.sample_seconds:return False
            self.last_submitted=stamp
            if self.pending is not None:self.replaced+=1
            self.pending=(packet.frame.copy(),packet.stream_id,packet.frame_index,packet.media_time_seconds,packet.source_kind)
            self.condition.notify()
        return True

    def command(self,kind,value=None):
        with self.condition:
            if self.stopping:return
            if len(self.commands)>=4:raise ValueError("Kartierung arbeitet; kurz warten.")
            self.commands.append((kind,value));self.condition.notify()

    def snapshot(self):
        with self.condition:return self.snapshot_value

    def take_events(self):
        with self.condition:
            events,self.events=self.events,[]
        return events

    def run(self):
        engine=self.engine_factory()
        while True:
            with self.condition:
                self.condition.wait_for(lambda:self.stopping or self.commands or self.pending is not None)
                if self.stopping:return
                if self.commands:
                    command=self.commands.pop(0);packet=None
                else:
                    command=None;packet,self.pending=self.pending,None
            started=time.monotonic()
            try:
                if command:
                    kind,value=command
                    if kind=="reset":engine=self.engine_factory()
                    elif kind=="origin":engine.set_origin(value)
                    elif kind=="export":engine.export(value)
                    else:raise ValueError("Unbekannter Kartierungsauftrag.")
                    event=dict(code="FIELD_MAP_"+kind.upper(),message=str(value) if kind=="export" else kind)
                else:
                    result=engine.process(*packet)
                    event=dict(code="FIELD_MAP_FRAME",message=result["reason"],decision=result["decision"])
                snapshot=engine.snapshot();snapshot["work_ms"]=(time.monotonic()-started)*1000;snapshot["replaced_pending"]=self.replaced
                with self.condition:self.snapshot_value=snapshot
                if self.diagnostics:self.diagnostics.record(event["code"],event["message"],
                    keyframes=snapshot["keyframes"],mapped_candidates=len(snapshot["objects"]),origin_set=snapshot["origin_anchor"] is not None,
                    source_frame_index=snapshot["source_frame_index"],**{k:v for k,v in event.items() if k not in ("code","message")})
            except Exception as exc:
                event=dict(code="FIELD_MAP_ERROR",message=f"{type(exc).__name__}: {exc}")
                if self.diagnostics:self.diagnostics.record(event["code"],event["message"],"WARNING")
            with self.condition:self.events=(self.events+[event])[-30:]

    def close(self):
        self.enabled=False
        with self.condition:self.stopping=True;self.pending=None;self.condition.notify_all()
        self.thread.join(timeout=15)
