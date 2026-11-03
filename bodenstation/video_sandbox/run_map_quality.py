"""Evaluate raw-image checkpoints on an existing immutable pixel mosaic."""

import argparse
import csv
import json
import os
from pathlib import Path

import cv2
import numpy as np

from map_quality import draw_quality_map,draw_reference_crops,evaluate_references
from object_mapping import load_bundle
from run_stitching import BASE,digest,save_image,write_manifest

CODE_FILES = ("map_quality.py","run_map_quality.py","map_quality_viewer.py")


def quality_provenance(bundle,reference_path):
    return dict(map_manifest_sha256=bundle.manifest_sha256,references_sha256=digest(reference_path),
                opencv_version=cv2.__version__,numpy_version=np.__version__,
                code_sha256={name:digest(BASE/name) for name in CODE_FILES})


def verify_quality(output,provenance):
    summary = json.loads((output/"summary.json").read_text())
    manifest = json.loads((output/"manifest.json").read_text())
    required = {"summary.json","quality.json","pairs.csv","observations.csv","references.json",
                "reference_disagreement.png","reference_sources.png"}
    if summary.get("provenance") != provenance or not required.issubset(manifest):
        raise ValueError("Gespeicherte Qualitaetspruefung gehoert zu anderen Eingaben oder ist unvollstaendig.")
    for name,expected in manifest.items():
        if Path(name).name != name or digest(output/name) != expected:
            raise ValueError("Gespeicherte Qualitaetspruefung wurde veraendert: "+name)
    return summary


def export_quality(bundle,reference_path,output):
    provenance = quality_provenance(bundle,reference_path)
    if output.exists() and any(output.iterdir()):
        return verify_quality(output,provenance)
    references = json.loads(reference_path.read_text())
    report = evaluate_references(bundle,references)
    output.mkdir(exist_ok=True,parents=True)
    report["provenance"] = provenance
    (output/"quality.json").write_text(json.dumps(report,indent=2)+"\n")
    (output/"references.json").write_bytes(reference_path.read_bytes())
    pair_fields = ["landmark_id","surface","source_a","source_b","source_frame_separation","gap_map_px",
                   "declared_pair_tolerance_px","exceeds_declared_tolerance"]
    with (output/"pairs.csv").open("w",newline="",encoding="utf-8") as file:
        writer=csv.DictWriter(file,fieldnames=pair_fields,extrasaction="ignore")
        writer.writeheader();writer.writerows(report["pairs"])
    with (output/"observations.csv").open("w",newline="",encoding="utf-8") as file:
        writer=csv.DictWriter(file,fieldnames=["landmark_id","surface","source_frame_index","working_x","working_y",
                                             "map_x","map_y","declared_map_tolerance_px"])
        writer.writeheader()
        for landmark in report["landmarks"]:
            for obs in landmark["observations"]:
                writer.writerow(dict(landmark_id=landmark["landmark_id"],surface=landmark["surface"],
                    source_frame_index=obs["source_frame_index"],working_x=obs["working_point"][0],working_y=obs["working_point"][1],
                    map_x=obs["map_point"][0],map_y=obs["map_point"][1],declared_map_tolerance_px=obs["declared_map_tolerance_px"]))
    save_image(output/"reference_disagreement.png",draw_quality_map(bundle,report))
    save_image(output/"reference_sources.png",draw_reference_crops(bundle,report))
    summary=dict(status=report["status"],groups=report["groups"],landmarks=len(report["landmarks"]),
                 observations=sum(len(l["observations"]) for l in report["landmarks"]),
                 provenance=provenance,limitations=report["limitations"])
    (output/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    write_manifest(output)
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map-dir",type=Path,default=BASE/"test_results/video_mapping_parking_49817")
    parser.add_argument("--references",type=Path,default=BASE/"testdata/map_references/parking_49817_v1.json")
    parser.add_argument("--output-dir",type=Path,default=BASE/"test_results/map_quality_parking_v1")
    parser.add_argument("--show",action="store_true")
    parser.add_argument("--gui-check",action="store_true")
    options=parser.parse_args()
    if options.gui_check:os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    cv2.setNumThreads(1)
    bundle=load_bundle(options.map_dir.expanduser().resolve())
    output=options.output_dir.expanduser().resolve()
    summary=export_quality(bundle,options.references.expanduser().resolve(),output)
    print(json.dumps(dict(status=summary["status"],landmarks=summary["landmarks"],observations=summary["observations"],groups=summary["groups"]),indent=2),flush=True)
    if options.show or options.gui_check:
        from map_quality_viewer import show_quality
        code=show_quality(bundle.directory,output,options.gui_check)
        if options.gui_check:write_manifest(output)
        return code
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError,ValueError,KeyError) as exc:
        raise SystemExit("Kartenqualitaet: "+str(exc)+" Bestehende Nachweise erhalten; neuen --output-dir verwenden.")
