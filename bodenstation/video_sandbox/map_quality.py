"""Image checkpoints separate from registration matches; never infer ground accuracy."""

from itertools import combinations
import math
import re

import cv2
import numpy as np

from stitching import project_points


def validate_references(data, bundle):
    if (not isinstance(data,dict) or type(data.get("schema_version")) is not int or data.get("schema_version") != 1
            or data.get("coordinate_space") != "working_image_pixels"):
        raise ValueError("Unbekanntes Bildreferenzformat.")
    if data.get("video_sha256") != bundle.summary["provenance"].get("video_sha256"):
        raise ValueError("Bildreferenzen gehoeren zu einem anderen Video.")
    tolerance = data.get("marking_tolerance_px")
    if isinstance(tolerance,bool) or not isinstance(tolerance,(int,float)) or not math.isfinite(tolerance) or not .25 <= tolerance <= 10:
        raise ValueError("Markierungstoleranz muss zwischen 0,25 und 10 Arbeitsbildpixeln liegen.")
    if not isinstance(data.get("annotation_method"),str) or not data["annotation_method"].strip():
        raise ValueError("Herkunft der Bildmarkierungen fehlt.")
    frames = {f["metadata"]["source_frame_index"]:f for f in bundle.frames}
    specifications = data.get("frames")
    if not isinstance(specifications,dict):
        raise ValueError("Quellbildpruefsummen fehlen.")
    landmarks = data.get("landmarks")
    if not isinstance(landmarks,list) or not 1 <= len(landmarks) <= 100:
        raise ValueError("Ein bis 100 Bildreferenzen erforderlich.")
    ids = set()
    for landmark in landmarks:
        if not isinstance(landmark,dict):
            raise ValueError("Ungueltige Bildreferenz.")
        ident = landmark.get("landmark_id")
        if not isinstance(ident,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}",ident) or ident in ids:
            raise ValueError("Bildstellen brauchen eindeutige IDs.")
        ids.add(ident)
        if landmark.get("surface") not in ("ground","elevated"):
            raise ValueError("Boden und erhoehte Bildstellen muessen getrennt sein.")
        if not isinstance(landmark.get("label"),str) or not 1 <= len(landmark["label"]) <= 200:
            raise ValueError("Messpunktbeschreibung fehlt.")
        observations = landmark.get("observations")
        if not isinstance(observations,list) or not 2 <= len(observations) <= 30:
            raise ValueError("Jede Bildstelle braucht mindestens zwei verschiedene Ansichten.")
        used = set()
        for observation in observations:
            if not isinstance(observation,dict):
                raise ValueError("Ungueltige Beobachtung.")
            index = observation.get("source_frame_index")
            if type(index) is not int or index not in frames or index in used:
                raise ValueError("Quellframe fehlt oder wird doppelt verwendet.")
            used.add(index)
            meta = frames[index]["metadata"]
            expected = {k:meta[k] for k in ("working_size","working_bgr_sha256")}
            if specifications.get(str(index)) != expected:
                raise ValueError("Arbeitsbild oder Groesse passt nicht zur Bildreferenz.")
            point = observation.get("point")
            if (not isinstance(point,list) or len(point) != 2
                    or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in point)):
                raise ValueError("Ungueltiger Bildreferenzpunkt.")
            width,height = meta["working_size"]
            if not (0 <= point[0] <= width-1 and 0 <= point[1] <= height-1):
                raise ValueError("Bildreferenz liegt ausserhalb des Arbeitsbilds.")
    return data


def mapped_tolerance(matrix, point, tolerance):
    """Map four corners of a declared square marking tolerance, not a confidence interval."""
    centre = project_points(matrix,[point])[0]
    offsets = np.array([[-1,-1],[1,-1],[1,1],[-1,1]],float)*tolerance
    mapped = project_points(matrix,np.asarray(point)+offsets)
    return float(np.max(np.linalg.norm(mapped-centre,axis=1)))


def evaluate_references(bundle, references):
    validate_references(references,bundle)
    frames = {f["metadata"]["source_frame_index"]:f for f in bundle.frames}
    landmarks,pairs = [],[]
    for landmark in references["landmarks"]:
        observations = []
        for observation in sorted(landmark["observations"],key=lambda o:o["source_frame_index"]):
            index = observation["source_frame_index"]
            frame = frames[index]
            point = project_points(frame["matrix"],[observation["point"]])[0]
            observations.append(dict(source_frame_index=index,image_id=frame["metadata"]["image_id"],
                working_point=observation["point"],map_point=point.tolist(),
                declared_map_tolerance_px=mapped_tolerance(frame["matrix"],observation["point"],references["marking_tolerance_px"])))
        local = []
        for a,b in combinations(observations,2):
            difference = np.asarray(b["map_point"])-a["map_point"]
            gap = float(np.linalg.norm(difference))
            budget = a["declared_map_tolerance_px"]+b["declared_map_tolerance_px"]
            row = dict(landmark_id=landmark["landmark_id"],surface=landmark["surface"],
                source_a=a["source_frame_index"],source_b=b["source_frame_index"],
                source_frame_separation=b["source_frame_index"]-a["source_frame_index"],
                difference_map_px=difference.tolist(),gap_map_px=gap,declared_pair_tolerance_px=budget,
                exceeds_declared_tolerance=gap > budget)
            local.append(row)
            pairs.append(row)
        longest = max(local,key=lambda r:r["source_frame_separation"])
        landmarks.append(dict(landmark_id=landmark["landmark_id"],label=landmark["label"],surface=landmark["surface"],
            observations=observations,max_pair_gap_px=max(p["gap_map_px"] for p in local),
            long_baseline_gap_px=longest["gap_map_px"],long_baseline_source_frames=[longest["source_a"],longest["source_b"]],
            pairs_above_declared_tolerance=sum(p["exceeds_declared_tolerance"] for p in local)))
    groups = {}
    for surface in ("ground","elevated"):
        rows = [p for p in pairs if p["surface"] == surface]
        gaps = [p["gap_map_px"] for p in rows]
        groups[surface] = dict(landmarks=sum(l["surface"] == surface for l in landmarks),pair_comparisons=len(rows),
            median_gap_px=float(np.median(gaps)) if gaps else None,
            max_gap_px=max(gaps) if gaps else None,
            pairs_above_declared_tolerance=sum(p["exceeds_declared_tolerance"] for p in rows))
    return dict(schema_version=1,reference_id=references.get("reference_id"),units="map_pixels",georeferenced=False,
        status="image_consistency_only",groups=groups,landmarks=landmarks,pairs=pairs,
        marking_tolerance_working_px=references["marking_tolerance_px"],
        tolerance_definition="Sum of mapped per-observation square marking tolerances. Declared comparison budget, not an empirical confidence interval.",
        limitations="Approximate visual annotations independent of automatic matching, on development footage. Shared-image pair comparisons are dependent. Disagreement mixes annotation, registration and scene-depth effects; not surveyed ground error or GPS accuracy. No correction has been fitted to these checkpoints.")


def draw_quality_map(bundle, report):
    image = bundle.image.copy()
    for landmark in report["landmarks"]:
        color = (70,220,70) if landmark["surface"] == "ground" else (0,155,255)
        points = np.array([o["map_point"] for o in landmark["observations"]])
        centre = points.mean(axis=0)
        anchor = tuple(np.rint(centre).astype(int))
        for point in points:
            xy = tuple(np.rint(point).astype(int))
            cv2.line(image,anchor,xy,color,2,cv2.LINE_AA)
            cv2.drawMarker(image,xy,color,cv2.MARKER_CROSS,12,1)
        label = f"{landmark['landmark_id']} {landmark['max_pair_gap_px']:.1f}px"
        origin = (max(0,anchor[0]+8),max(18,anchor[1]-8))
        cv2.putText(image,label,origin,cv2.FONT_HERSHEY_SIMPLEX,.5,(0,0,0),3,cv2.LINE_AA)
        cv2.putText(image,label,origin,cv2.FONT_HERSHEY_SIMPLEX,.5,color,1,cv2.LINE_AA)
    return image


def draw_reference_crops(bundle, report):
    frames = {f["metadata"]["source_frame_index"]:f for f in bundle.frames}
    max_views = max(len(l["observations"]) for l in report["landmarks"])
    # Bounded sheet: landmarks may have up to 30 observations; this preview
    # shows first/middle/last. All observations remain available in the report.
    columns = min(3,max_views)
    sheet = np.full((len(report["landmarks"])*200,columns*300,3),245,np.uint8)
    for row,landmark in enumerate(report["landmarks"]):
        obs = landmark["observations"]
        chosen = sorted(set(np.rint(np.linspace(0,len(obs)-1,min(3,len(obs)))).astype(int)))
        for column,index in enumerate(chosen):
            observation = obs[index]
            frame = frames[observation["source_frame_index"]]["image"]
            px,py = observation["working_point"]
            x,y = int(round(px)),int(round(py))
            x0,y0=max(0,x-65),max(0,y-40)
            x1,y1=min(frame.shape[1],x+66),min(frame.shape[0],y+41)
            tile = np.full((81,131,3),25,np.uint8)
            tile[:y1-y0,:x1-x0] = frame[y0:y1,x0:x1]
            cv2.drawMarker(tile,(x-x0,y-y0),(0,220,255),cv2.MARKER_CROSS,11,1)
            tile = cv2.resize(tile,(262,162),interpolation=cv2.INTER_NEAREST)
            left,top = column*300,row*200
            sheet[top:top+162,left:left+262] = tile
            label=f"{landmark['landmark_id']} source {observation['source_frame_index']} ({px:g},{py:g})"
            cv2.putText(sheet,label,(left+4,top+184),cv2.FONT_HERSHEY_SIMPLEX,.43,(0,0,0),1)
    return sheet
