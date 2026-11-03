"""Map test videos with automatic keyframes and inspectable acceptance decisions."""

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import urllib.request

import cv2
import numpy as np

from run_stitching import BASE,create_artifacts,digest,save_image,verify_existing,write_manifest
from stitching import StitchingConfig,StitchingError,estimate_pair,project_points
from video_keyframes import KeyframeSelector,SelectionConfig,sample_video

CODE_FILES = ("video_keyframes.py","run_video_mapping.py","video_mapping_viewer.py",
              "stitching.py","run_stitching.py","stitching_viewer.py")


def download_source(source):
    path = BASE/"testdata/stitching"/source["filename"]
    path.parent.mkdir(exist_ok=True,parents=True)
    if not path.exists():
        temporary = path.with_suffix(".download")
        try:
            with urllib.request.urlopen(source["download"],timeout=30) as response,temporary.open("wb") as file:
                while True:
                    block = response.read(1024*1024)
                    if not block:break
                    file.write(block)
            if digest(temporary) != source["sha256"]:
                raise StitchingError("Download stimmt nicht mit der dokumentierten Quelle ueberein.")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    if digest(path) != source["sha256"]:
        raise StitchingError("Testvideo hat eine unerwartete Pruefsumme.")
    return path


def chain_check(result,images,config):
    try:
        pair = estimate_pair(images[-1],images[0],config,seed_offset=100)
        chained = np.linalg.inv(result.transforms[0])@result.transforms[-1]
        points = pair.source_points[pair.inlier_mask]
        deltas = np.linalg.norm(project_points(chained,points)-project_points(pair.homography,points),axis=1)
        return dict(status="available",points=len(points),median_difference_px=float(np.median(deltas)),
                    p95_difference_px=float(np.percentile(deltas,95)),
                    scope="Internal direct-versus-chain check on same footage, not ground truth.")
    except StitchingError as exc:
        return dict(status="not_available",reason=str(exc))


def run_mapping(video,output,selection_config,source=None):
    config = StitchingConfig()
    provenance = dict(video_sha256=digest(video),source=source,
                      selection_configuration=asdict(selection_config),configuration=asdict(config),
                      opencv_version=cv2.__version__,code_sha256={name:digest(BASE/name) for name in CODE_FILES})
    if output.exists() and any(output.iterdir()):
        if (output/"rejected.json").exists():
            saved = json.loads((output/"rejected.json").read_text())
            manifest = json.loads((output/"manifest.json").read_text())
            required = {"rejected.json","selection.json","selection_contact_sheet.png"}
            if saved["provenance"] != provenance or not required.issubset(manifest):
                raise StitchingError("Gespeicherte Ablehnung passt nicht zu diesem Lauf.")
            for name,expected in manifest.items():
                if Path(name).name != name or digest(output/name) != expected:
                    raise StitchingError("Gespeicherte Ablehnung wurde veraendert.")
            return saved
        selection = json.loads((output/"selection.json").read_text())
        manifest = json.loads((output/"manifest.json").read_text())
        if not {"selection.json","selection_contact_sheet.png"}.issubset(manifest):
            raise StitchingError("Gespeicherter Auswahlbericht fehlt.")
        provenance.update(frame_indices=selection["selected_frame_indices"],video_info=selection["video_info"])
        return verify_existing(output,provenance)
    selector = KeyframeSelector(selection_config,config)
    video_info = None
    for image,metadata,video_info in sample_video(video,selection_config):
        selector.add(image,metadata,final=metadata["source_frame_index"] == video_info["total_frames"]-1)
    report = selector.report(video_info)
    output.mkdir(exist_ok=True,parents=True)
    (output/"selection.json").write_text(json.dumps(report,indent=2)+"\n")
    save_image(output/"selection_contact_sheet.png",selector.contact_sheet())
    provenance.update(frame_indices=report["selected_frame_indices"],video_info=video_info)
    # Persist selection-derived fields separately: input verification can precede decoding.
    input_provenance = {key:value for key,value in provenance.items() if key not in ("frame_indices","video_info")}
    try:
        if len(selector.images) < 2:
            raise StitchingError("Weniger als zwei geeignete unterschiedliche Schluesselbilder.")
        result = create_artifacts(selector.images,selector.metadata,output,config)
    except StitchingError as exc:
        rejected = dict(status="rejected",provenance=input_provenance,selection=report["counts"],
                        selected_frame_indices=report["selected_frame_indices"],reason=str(exc),details=exc.details)
        (output/"rejected.json").write_text(json.dumps(rejected,indent=2)+"\n")
        write_manifest(output)
        return rejected
    closure = chain_check(result,selector.images,config)
    warnings = []
    if source and source.get("scene_warning"):
        warnings.append(source["scene_warning"])
    if selection_config.crop_top_fraction:
        warnings.append("Nur der dokumentierte untere Bildausschnitt wird kartiert. Beschnitt beseitigt keine Hoehenparallaxe.")
    if not report["sampled_tail_connected"]:
        warnings.append("Das Videoende ist nicht mit der Karte verbunden; keine vollstaendige Videokartierung.")
    if report["counts"]["registration_rejected"]:
        warnings.append("Einige Pruefbilder wurden nicht registriert. Ihr Inhalt ist nicht als kartiert nachgewiesen.")
    if closure["status"] != "available":
        warnings.append("Keine direkte Erst-/Letztbildkontrolle moeglich; Kettendrift nicht dadurch geprueft.")
    elif closure["p95_difference_px"] > 3:
        warnings.append("Interne Kettenabweichung ueber 3 px; Karte visuell und mit Referenzen pruefen.")
    summary = dict(status="completed",**result.summary,provenance=provenance,
                   selection=report["counts"],selected_frame_indices=report["selected_frame_indices"],
                   frame_indices=report["selected_frame_indices"],video_info=video_info,
                   sampled_tail_connected=report["sampled_tail_connected"],warnings=warnings,
                   last_sample_selected=report["last_sample_selected"],
                   pairs=[dict(source_image=i,target_image=i-1,**pair.diagnostics) for i,pair in enumerate(result.registrations,1)],
                   chain_consistency=closure,
                   limitations="Development pixel mosaic with automatic keyframe heuristics; not an orthophoto. Trees, structures and moving objects may ghost. No surveyed accuracy, GPS, semantic bucket detection or flight control.")
    (output/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    write_manifest(output)
    return summary


def main():
    sources = json.loads((BASE/"testdata/video_mapping_sources.json").read_text())
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--source",choices=sorted(sources),default=None)
    inputs.add_argument("--video",type=Path)
    parser.add_argument("--output-dir",type=Path)
    parser.add_argument("--sample-seconds",type=float,default=.5)
    parser.add_argument("--max-width",type=int,default=960)
    parser.add_argument("--crop-top-fraction",type=float,default=0.,help="Bewusster Beschnitt des oberen Bildanteils (0 bis 0.6), z.B. 0.30 fuer einen Horizont-Gegenversuch")
    parser.add_argument("--show",action="store_true")
    parser.add_argument("--gui-check",action="store_true")
    args = parser.parse_args()
    if args.gui_check:os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
    cv2.setNumThreads(1)
    source_key = args.source or "field_823"
    source = None if args.video else sources[source_key]
    video = args.video.expanduser().resolve() if args.video else download_source(source)
    output = (args.output_dir or BASE/"test_results"/("video_mapping_custom" if args.video else "video_mapping_"+source_key)).expanduser().resolve()
    config = SelectionConfig(sample_seconds=args.sample_seconds,max_width=args.max_width,crop_top_fraction=args.crop_top_fraction)
    summary = run_mapping(video,output,config,source)
    print(json.dumps({key:summary[key] for key in ("status","selection","selected_frame_indices")},indent=2),flush=True)
    if summary["status"] == "rejected":
        print("Keine Karte: "+summary["reason"],flush=True)
        return 2
    print("Karte: "+str(output/"mosaic.png"),flush=True)
    for warning in summary["warnings"]:print("Hinweis: "+warning,flush=True)
    if args.show or args.gui_check:
        from video_mapping_viewer import show_mapping
        code = show_mapping(output,args.gui_check)
        if args.gui_check:write_manifest(output)
        return code
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError,ValueError,KeyError) as exc:
        raise SystemExit("Videokartierung: "+str(exc)+" Bestehende Laeufe erhalten; neuen --output-dir verwenden.")
