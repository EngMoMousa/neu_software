"""Select bounded, quality-checked video keyframes without altering archived stitching."""

from dataclasses import asdict, dataclass
import hashlib
import math

import cv2
import numpy as np

from stitching import (StitchingConfig, StitchingError, corners, detect_features,
                       estimate_pair, project_points)


@dataclass(frozen=True)
class SelectionConfig:
    sample_seconds: float = .5
    max_width: int = 960
    crop_top_fraction: float = 0.
    min_sharpness: float = 12.
    min_motion_fraction: float = .06
    min_new_fraction: float = .08
    max_candidates: int = 120
    max_keyframes: int = 20

    def __post_init__(self):
        for name in ("sample_seconds", "min_sharpness", "min_motion_fraction", "min_new_fraction"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError("Ungueltige Bildauswahl: "+name)
        if self.min_new_fraction >= 1 or self.min_motion_fraction >= 1:
            raise ValueError("Bewegungs- und Flaechenanteile muessen kleiner als eins sein.")
        if (isinstance(self.crop_top_fraction,bool) or not isinstance(self.crop_top_fraction,(int,float))
                or not math.isfinite(self.crop_top_fraction) or not 0 <= self.crop_top_fraction <= .6):
            raise ValueError("Oberer Bildbeschnitt muss zwischen 0 und 0,6 liegen.")
        for name, low, high in (("max_width",160,1920),("max_candidates",2,300),("max_keyframes",2,30)):
            value = getattr(self,name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError("Ungueltige Bildauswahl: "+name)


def candidate_indices(total, fps, config):
    if type(total) is not int or total < 2 or not math.isfinite(fps) or fps <= 0:
        raise StitchingError("Video braucht mindestens zwei Bilder und eine gueltige Bildrate.")
    step = max(1, round(fps*config.sample_seconds))
    indices = sorted(set(range(0,total,step)) | {total-1})
    if len(indices) > config.max_candidates:
        raise StitchingError("Zu viele Pruefbilder; --sample-seconds erhoehen.",
                             dict(candidates=len(indices), maximum=config.max_candidates))
    return indices


def sample_video(path, config):
    """Seek verified source indices and yield resized pixels plus exact resize matrices."""
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise StitchingError("Video konnte nicht geoeffnet werden.")
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        indices = candidate_indices(total,fps,config)
        for index in indices:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES,index):
                raise StitchingError("Quellframe kann nicht angesprungen werden.")
            ok, image = cap.read()
            if not ok or abs(cap.get(cv2.CAP_PROP_POS_FRAMES)-(index+1)) > .5:
                raise StitchingError("Quellframe wurde nicht eindeutig dekodiert.")
            h,w = image.shape[:2]
            crop_y = round(h*config.crop_top_fraction)
            image = image[crop_y:]
            crop_h = h-crop_y
            scale = min(1.,config.max_width/w)
            ww,hh = round(w*scale),round(crop_h*scale)
            work = cv2.resize(image,(ww,hh),interpolation=cv2.INTER_AREA) if scale < 1 else image.copy()
            sx,sy = ww/w,hh/crop_h
            meta = dict(source_frame_index=index, video_time_seconds=index/fps,
                        original_size=[w,h],working_size=[ww,hh],
                        crop_rect_source=[0,crop_y,w,crop_h],
                        source_to_work=[[sx,0,(sx-1)/2],[0,sy,(sy-1)/2-sy*crop_y],[0,0,1.]],
                        working_bgr_sha256=hashlib.sha256(work.tobytes()).hexdigest())
            yield work,meta,dict(fps=fps,total_frames=total,candidate_indices=indices)
    finally:
        cap.release()


def pair_novelty(matrix, source_shape, target_shape):
    projected = project_points(matrix,corners(source_shape))
    target = corners(target_shape)
    # Clip in float64. intersectConvexConvex can return a spurious area when
    # almost-identical edges coincide after float32 rounding (identity views).
    polygon = projected.copy()
    for axis,bound,sign in ((0,0.,1),(0,target_shape[1]-1.,-1),
                            (1,0.,1),(1,target_shape[0]-1.,-1)):
        if not len(polygon):break
        clipped = []
        for a,b in zip(polygon,np.roll(polygon,-1,axis=0)):
            inside_a = sign*(a[axis]-bound) >= 0
            inside_b = sign*(b[axis]-bound) >= 0
            if inside_a:clipped.append(a)
            if inside_a != inside_b:
                fraction = (bound-a[axis])/(b[axis]-a[axis])
                clipped.append(a+fraction*(b-a))
        polygon = np.asarray(clipped,np.float64).reshape(-1,2)
    def area(points):
        return abs(float(np.sum(points[:,0]*np.roll(points[:,1],-1)-points[:,1]*np.roll(points[:,0],-1))))/2 if len(points) >= 3 else 0.
    new_fraction = float(np.clip(1-area(polygon)/area(projected),0,1))
    diagonal = math.hypot(target_shape[0],target_shape[1])
    motion = float(np.median(np.linalg.norm(projected-target,axis=1))/diagonal)
    return dict(new_fraction=new_fraction,corner_motion_fraction=motion)


class KeyframeSelector:
    def __init__(self, config=None, stitching_config=None):
        self.config = config or SelectionConfig()
        self.stitching_config = stitching_config or StitchingConfig()
        self.images, self.metadata, self.decisions, self.thumbnails = [],[],[],[]
        self.last_features = None
        self.last_source_index = -1

    def add(self, image, metadata, final=False):
        index = metadata["source_frame_index"]
        if type(index) is not int or index <= self.last_source_index:
            raise ValueError("Quellframes muessen streng aufsteigen.")
        if len(self.decisions) >= self.config.max_candidates:
            raise StitchingError("Maximale Zahl der Pruefbilder erreicht.")
        self.last_source_index = index
        row = dict(source_frame_index=index,video_time_seconds=metadata["video_time_seconds"])
        thumbnail = cv2.resize(image,(240,round(image.shape[0]*240/image.shape[1])),interpolation=cv2.INTER_AREA)
        self.thumbnails.append(thumbnail)
        self.decisions.append(row)
        if len(self.images) >= self.config.max_keyframes:
            row.update(decision="keyframe_limit",reason="Kartenlimit erreicht; dieser Videoteil ist nicht kartiert.")
            return row
        gray = cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(gray,cv2.CV_64F).var())
        row["sharpness_laplacian_variance"] = sharpness
        if sharpness < self.config.min_sharpness:
            row.update(decision="low_sharpness",reason="Zu geringe Bildschaerfe am Arbeitsbild.")
            return row
        features = detect_features(image,self.stitching_config)
        row["features"] = len(features[0])
        if features[1] is None or len(features[0]) < self.stitching_config.min_matches:
            row.update(decision="insufficient_features",reason="Zu wenige lokale Bildmerkmale.")
            return row
        if self.images:
            try:
                pair = estimate_pair(image,self.images[-1],self.stitching_config,
                                     features,self.last_features,len(self.images))
            except StitchingError as exc:
                row.update(decision="registration_rejected",reason=str(exc),registration=exc.details)
                return row
            novelty = pair_novelty(pair.homography,image.shape,self.images[-1].shape)
            row.update(reference_source_frame=self.metadata[-1]["source_frame_index"],
                       registration=pair.diagnostics,**novelty)
            endpoint = final and (novelty["new_fraction"] >= self.config.min_new_fraction/4
                                  or novelty["corner_motion_fraction"] >= self.config.min_motion_fraction/4)
            if (novelty["new_fraction"] < self.config.min_new_fraction
                    and novelty["corner_motion_fraction"] < self.config.min_motion_fraction and not endpoint):
                row.update(decision="redundant",reason="Zu wenig neue Flaeche oder Ansichtsbewegung.")
                return row
            row["selected_as_endpoint"] = endpoint
        row.update(decision="selected",image_id=len(self.images))
        self.images.append(image.copy())
        self.metadata.append(dict(metadata,image_id=len(self.images)-1))
        self.last_features = features
        return row

    def report(self, video_info):
        counts = {name:sum(r["decision"] == name for r in self.decisions) for name in
                  ("selected","redundant","low_sharpness","insufficient_features","registration_rejected","keyframe_limit")}
        selected_indices = [m["source_frame_index"] for m in self.metadata]
        # Last usable registration is evidence of connection to the last anchor,
        # even when it adds too little new content to become another keyframe.
        connected = [r["source_frame_index"] for r in self.decisions if r["decision"] in ("selected","redundant")]
        return dict(schema_version=1,configuration=asdict(self.config),video_info=video_info,
                    counts=counts,selected_frame_indices=selected_indices,
                    last_connected_source_frame=max(connected,default=None),
                    last_sampled_source_frame=self.decisions[-1]["source_frame_index"] if self.decisions else None,
                    sampled_tail_connected=bool(connected) and max(connected) == self.decisions[-1]["source_frame_index"],
                    last_sample_selected=bool(self.decisions) and self.decisions[-1]["decision"] == "selected",
                    candidates=self.decisions,
                    limitation="Quality and novelty are development heuristics at working resolution. Registered frames do not prove correct ground geometry. Rejected gaps are not mapped.")

    def contact_sheet(self):
        columns,cell_width,cell_height = 4,250,185
        rows = max(1,math.ceil(len(self.thumbnails)/columns))
        sheet = np.full((rows*cell_height,columns*cell_width,3),35,np.uint8)
        for index,(thumb,row) in enumerate(zip(self.thumbnails,self.decisions)):
            x,y = index%columns*cell_width,index//columns*cell_height
            h = min(thumb.shape[0],cell_height-40)
            sheet[y:y+h,x:x+thumb.shape[1]] = thumb[:h]
            color = (80,220,80) if row["decision"] == "selected" else (190,190,190)
            cv2.putText(sheet,f"Frame {row['source_frame_index']}",(x+4,y+cell_height-24),cv2.FONT_HERSHEY_SIMPLEX,.43,color,1)
            cv2.putText(sheet,row["decision"],(x+4,y+cell_height-7),cv2.FONT_HERSHEY_SIMPLEX,.43,color,1)
        return sheet
