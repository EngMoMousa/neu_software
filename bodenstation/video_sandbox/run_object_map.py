"""Detect color targets in source frames, map them and retain every association decision."""

import argparse
import csv
import json
import os
from pathlib import Path

import cv2

from object_mapping import ObjectRegistry, detect_color_targets, load_bundle, map_detections, validate_profile
from object_map_fixture import create_fixture_bundle, evaluate_objects
from run_stitching import digest, save_image, write_manifest

BASE = Path(__file__).resolve().parent
CODE_FILES = ("object_mapping.py","object_map_fixture.py","run_object_map.py","object_map_viewer.py")
COLORS = {"blue_target": (225,125,35), "red_target": (50,65,230)}


def csv_rows(path, rows, fields):
    with path.open("w",newline="",encoding="utf-8") as file:
        writer = csv.DictWriter(file,fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key:row.get(key) for key in fields})


def analyze_bundle(bundle, profile):
    registry = ObjectRegistry(profile["association"])
    frames, rejections = [], []
    for frame in bundle.frames:
        meta = frame["metadata"]
        detections,masks,rejected = detect_color_targets(frame["image"],profile)
        observations,map_rejected = map_detections(detections,meta,frame["matrix"],bundle.valid_mask)
        registry.add_frame(meta["image_id"],observations)
        rejections.extend(dict(image_id=meta["image_id"],stage="segmentation",**r) for r in rejected)
        rejections.extend(dict(image_id=meta["image_id"],stage="projection",**r) for r in map_rejected)
        frames.append(dict(metadata=meta,image=frame["image"],detections=detections,masks=masks))
    return registry,frames,rejections


def export_result(bundle,profile,output,provenance,truth=None):
    registry,frames,rejections = analyze_bundle(bundle,profile)
    objects = registry.objects()
    observations = registry.observations
    annotated = bundle.image.copy()
    dots = bundle.image.copy()
    for observation in observations:
        point = tuple(round(v) for v in observation["map_point"])
        color = COLORS.get(observation["class_id"],(60,190,70)) if observation["object_id"] else (0,170,255)
        cv2.circle(dots,point,3,color,-1,cv2.LINE_AA)
    for obj in objects:
        point = tuple(round(v) for v in obj["map_point"])
        color = COLORS.get(obj["class_id"],(60,190,70)) if obj["status"] == "confirmed" else (140,140,140)
        cv2.circle(annotated,point,13,color,2,cv2.LINE_AA)
        cv2.circle(annotated,point,3,color,-1)
        label = obj["object_id"]+("?" if obj["status"] != "confirmed" else "")
        origin = (max(0,point[0]-16),max(16,point[1]-18))
        cv2.putText(annotated,label,origin,cv2.FONT_HERSHEY_SIMPLEX,.5,(0,0,0),3,cv2.LINE_AA)
        cv2.putText(annotated,label,origin,cv2.FONT_HERSHEY_SIMPLEX,.5,color,1,cv2.LINE_AA)
    save_image(output/"base_map.png",bundle.image)
    save_image(output/"object_map.png",annotated)
    save_image(output/"observations_map.png",dots)
    for frame in frames:
        index = frame["metadata"]["image_id"]
        overlay = frame["image"].copy()
        for detection in frame["detections"]:
            x,y,w,h = detection["bbox"]
            color = COLORS.get(detection["class_id"],(60,190,70))
            cv2.rectangle(overlay,(x,y),(x+w,y+h),color,2)
            cv2.circle(overlay,tuple(round(v) for v in detection["point"]),3,color,-1)
        save_image(output/f"source_overlay_{index:02d}.png",overlay)
        for class_id,mask in frame["masks"].items():
            save_image(output/f"mask_{class_id}_{index:02d}.png",mask)
    report = dict(schema_version=1,units="map_pixels",georeferenced=False,
        coordinate_system="upper-left origin; x right; y down; orientation of first source image",
        dataset_kind="synthetic_controlled" if truth else "unvalidated_color_candidates_in_existing_map",
        objects=objects,observations=observations,rejected=rejections,profile=profile,provenance=provenance,
        limitations="Color targets, not verified bucket classes. Static planar scene assumed. Centroid is not verified ground contact. Association ambiguity is retained without an object ID. No GPS or flight control.")
    (output/"objects.json").write_text(json.dumps(report,indent=2)+"\n")
    object_rows = [dict(o,map_x=o["map_point"][0],map_y=o["map_point"][1]) for o in objects]
    csv_rows(output/"objects.csv",object_rows,["object_id","class_id","status","map_x","map_y","views","max_observed_scatter_px","semantic_class_verified"])
    observation_rows = [dict(o,working_x=o["working_point"][0],working_y=o["working_point"][1],map_x=o["map_point"][0],map_y=o["map_point"][1]) for o in observations]
    csv_rows(output/"observations.csv",observation_rows,["observation_id","image_id","source_frame_index","class_id","object_id","association","working_x","working_y","map_x","map_y","working_area","map_area","measurement_point_kind"])
    summary = dict(schema_version=1,status="completed",dataset_kind=report["dataset_kind"],
        images=len(frames),observations=len(observations),confirmed_objects=sum(o["status"] == "confirmed" for o in objects),
        tentative_objects=sum(o["status"] == "tentative" for o in objects),ambiguous_observations=sum(o["object_id"] is None for o in observations),
        rejected_candidates=len(rejections),provenance=provenance,limitations=report["limitations"])
    if truth:
        summary["controlled_validation"] = evaluate_objects(objects,truth)
    (output/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    write_manifest(output)
    return summary


def verify_result(output,provenance):
    summary = json.loads((output/"summary.json").read_text())
    manifest = json.loads((output/"manifest.json").read_text())
    if summary.get("status") != "completed" or summary.get("provenance") != provenance:
        raise ValueError("Gespeicherter Objektlauf gehoert zu anderen Eingaben, Parametern oder Code.")
    required = {"summary.json","objects.json","objects.csv","observations.csv","object_map.png","observations_map.png","base_map.png"}
    required.update(f"source_overlay_{i:02d}.png" for i in range(summary["images"]))
    profile = json.loads((output/"objects.json").read_text())["profile"]
    required.update(f"mask_{c['id']}_{i:02d}.png" for i in range(summary["images"]) for c in profile["classes"])
    if not required.issubset(manifest):
        raise ValueError("Objektlauf ist unvollstaendig.")
    for name,expected in manifest.items():
        if Path(name).name != name or digest(output/name) != expected:
            raise ValueError("Objektlauf wurde veraendert: "+name)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map-dir",type=Path,help="Verifizierter Stitching-Lauf statt der synthetischen Kontrolldemo")
    parser.add_argument("--profile",type=Path,default=BASE/"profiles/map_colors.json")
    parser.add_argument("--output-dir",type=Path,default=BASE/"test_results/object_map_synthetic")
    parser.add_argument("--show",action="store_true")
    parser.add_argument("--gui-check",action="store_true")
    options = parser.parse_args()
    if options.gui_check:
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    cv2.setNumThreads(1)
    output = options.output_dir.expanduser().resolve()
    profile = validate_profile(json.loads(options.profile.read_text()))
    existing = output.exists() and any(output.iterdir())
    truth = None
    if options.map_dir:
        bundle_dir = options.map_dir.expanduser().resolve()
    else:
        bundle_dir = output/"input_map"
        if not existing:
            truth = create_fixture_bundle(bundle_dir)
        else:
            truth = json.loads((bundle_dir/"ground_truth.json").read_text())
    bundle = load_bundle(bundle_dir)
    provenance = dict(map_manifest_sha256=bundle.manifest_sha256,profile_sha256=digest(options.profile),
        opencv_version=cv2.__version__,code_sha256={name:digest(BASE/name) for name in CODE_FILES})
    if existing:
        summary = verify_result(output,provenance)
        print("Vorhandener Objektkarten-Lauf und Dateipruefsummen verifiziert.",flush=True)
    else:
        output.mkdir(parents=True,exist_ok=True)
        summary = export_result(bundle,profile,output,provenance,truth)
    print(json.dumps({key:summary[key] for key in ["dataset_kind","images","observations","confirmed_objects","tentative_objects","ambiguous_observations"]},indent=2),flush=True)
    if options.show or options.gui_check:
        from object_map_viewer import show_result
        code = show_result(output,check=options.gui_check)
        if options.gui_check:
            write_manifest(output)
        return code
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError,ValueError,KeyError) as exc:
        raise SystemExit("Objektkarte konnte nicht erstellt werden: "+str(exc)+" Fuer einen neuen Lauf einen neuen --output-dir verwenden.")
