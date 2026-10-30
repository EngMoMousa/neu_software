"""Independent synthetic plane/targets for a controlled detection-to-map demonstration."""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from run_stitching import create_artifacts, digest, write_manifest
from stitching import StitchingConfig, project_points


def make_fixture():
    rng = np.random.default_rng(20261030)
    gray = cv2.GaussianBlur(rng.integers(30, 185, (650,1000), dtype=np.uint8), (3,3), 0)
    ground = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for y in range(40,640,70):
        for x in range(20,980,95):
            cv2.putText(ground, f"{x}:{y}", (x,y), cv2.FONT_HERSHEY_SIMPLEX, .4, (235,235,235), 1)
    targets = [dict(truth_id="B1", class_id="blue_target", world_point=[250.,180.]),
               dict(truth_id="B2", class_id="blue_target", world_point=[520.,240.]),
               dict(truth_id="B3", class_id="blue_target", world_point=[550.,275.]),
               dict(truth_id="R1", class_id="red_target", world_point=[420.,400.]),
               dict(truth_id="R2", class_id="red_target", world_point=[760.,300.])]
    colors = {"blue_target": (220,75,25), "red_target": (25,40,225)}
    for target in targets:
        cv2.circle(ground, tuple(int(v) for v in target["world_point"]), 10, colors[target["class_id"]], -1)
    cv2.rectangle(ground, (820,480), (980,485), colors["blue_target"], -1)
    cv2.circle(ground, (100,140), 10, (20,220,220), -1)
    cv2.circle(ground, (2,45), 10, colors["blue_target"], -1)
    images, matrices, metadata = [], [], []
    for index,x in enumerate((0,100,200,300)):
        crop = np.array([[1.,0,-x],[0,1.,-40-index*5],[0,0,1.]])
        perspective = np.array([[1.,.005*index,0],[-.003*index,1.,0],[index*1e-5,-index*1.5e-5,1.]])
        matrix = perspective@crop
        image = cv2.warpPerspective(ground, matrix, (700,450))
        if index == 1:
            point = project_points(matrix, [[180.,300.]])[0]
            cv2.circle(image, tuple(np.rint(point).astype(int)), 10, colors["red_target"], -1)
        image = np.clip(image.astype(np.float32)*(.85,1.,1.1,.95)[index],0,255).astype(np.uint8)
        if index == 2:
            _, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY,90])
            image = cv2.imdecode(encoded,cv2.IMREAD_COLOR)
        images.append(image)
        matrices.append(matrix)
        metadata.append(dict(image_id=index,source_frame_index=index,video_time_seconds=None,
            original_size=[700,450],working_size=[700,450],source_to_work=np.eye(3).tolist(),
            working_bgr_sha256=hashlib.sha256(image.tobytes()).hexdigest()))
    truth = dict(schema_version=1, input_kind="synthetic textured plane and colored markers, not real buckets",
        targets=targets, world_to_source=[m.tolist() for m in matrices],
        transient=dict(class_id="red_target", world_point=[180.,300.], image_id=1),
        negative_controls=["yellow marker", "elongated blue patch", "border-cut blue patch", "single-view red marker"],
        limitation="Plane and colors are synthetic. This is not evidence of real bucket detection, real ground accuracy or GPS.")
    return images, metadata, truth


def create_fixture_bundle(directory):
    directory = Path(directory)
    if directory.exists() and any(directory.iterdir()):
        raise ValueError("Synthetischen Testlauf nicht ueberschreiben; neues Ergebnisverzeichnis waehlen.")
    images,metadata,truth = make_fixture()
    result = create_artifacts(images,metadata,directory,StitchingConfig())
    anchor_world_to_map = result.anchor_to_map@np.asarray(truth["world_to_source"][0])
    for target in truth["targets"]:
        target["expected_map_point"] = project_points(anchor_world_to_map,[target["world_point"]])[0].tolist()
    truth["transient"]["expected_map_point"] = project_points(anchor_world_to_map,[truth["transient"]["world_point"]])[0].tolist()
    (directory/"ground_truth.json").write_text(json.dumps(truth,indent=2)+"\n")
    summary = dict(status="completed", **result.summary,
        provenance=dict(input_kind=truth["input_kind"], frame_indices=list(range(len(images))),
            code_sha256={name:digest(Path(__file__).parent/name) for name in ("object_map_fixture.py","stitching.py")}),
        pairs=[dict(source_image=i,target_image=i-1,**pair.diagnostics) for i,pair in enumerate(result.registrations,1)],
        limitations=truth["limitation"])
    (directory/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    write_manifest(directory)
    return truth


def evaluate_objects(objects, truth, threshold=6.):
    confirmed = [o for o in objects if o["status"] == "confirmed"]
    used, rows = set(), []
    for target in truth["targets"]:
        matches = [(float(np.linalg.norm(np.asarray(o["map_point"])-target["expected_map_point"])),o)
                   for o in confirmed if o["class_id"] == target["class_id"]]
        matches.sort(key=lambda item:item[0])
        if not matches or matches[0][0] > threshold or matches[0][1]["object_id"] in used:
            raise ValueError("Bekanntes synthetisches Ziel fehlt oder ist falsch zugeordnet: "+target["truth_id"])
        error,obj = matches[0]
        used.add(obj["object_id"])
        rows.append(dict(truth_id=target["truth_id"],object_id=obj["object_id"],error_px=error,views=obj["views"]))
    if len(confirmed) != len(used):
        raise ValueError("Zusaetzliches bestaetigtes Objekt im synthetischen Versuch.")
    transient = truth["transient"]
    if any(o["status"] == "confirmed" and np.linalg.norm(np.asarray(o["map_point"])-transient["expected_map_point"]) <= threshold for o in objects):
        raise ValueError("Einmaliges Stoerobjekt wurde bestaetigt.")
    return dict(passed=True,expected_objects=len(truth["targets"]),confirmed_objects=len(confirmed),
        comparisons=rows,max_position_error_px=max(r["error_px"] for r in rows),
        transient_not_confirmed=True,scope="synthetic plane with independently known view transformations; no real bucket or GPS accuracy")
