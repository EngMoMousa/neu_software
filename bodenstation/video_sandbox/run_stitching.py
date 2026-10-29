"""Build an inspectable offline pixel mosaic from overlapping video frames."""

import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request

import cv2
import numpy as np

from stitching import StitchingConfig, StitchingError, corners, draw_registration, estimate_pair, project_points, stitch_images

BASE = Path(__file__).resolve().parent


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as file:
        for block in iter(lambda: file.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def demo_video():
    source = json.loads((BASE/"testdata/stitching_sources.json").read_text())["parking_49817"]
    path = BASE/"testdata/stitching/mixkit_49817.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        temporary = path.with_suffix(".download")
        try:
            with urllib.request.urlopen(source["download"], timeout=30) as response, temporary.open("wb") as file:
                for block in iter(lambda: response.read(1024*1024), b""):
                    file.write(block)
            if digest(temporary) != source["sha256"]:
                raise StitchingError("Download stimmt nicht mit der dokumentierten Quelle ueberein.")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    if digest(path) != source["sha256"]:
        raise StitchingError("Testvideo hat eine unerwartete Pruefsumme.")
    return path, source


def extract_frames(video, indices, max_width):
    if not 2 <= len(indices) <= 30 or indices != sorted(set(indices)) or indices[0] < 0 or max_width < 160:
        raise StitchingError("Zwei bis 30 streng aufsteigende Frameindizes und eine Breite ab 160 Pixeln erforderlich.")
    cap = cv2.VideoCapture(str(video))
    try:
        if not cap.isOpened():
            raise StitchingError("Eingabevideo konnte nicht geoeffnet werden.")
        fps, total = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not np.isfinite(fps) or fps <= 0 or indices[-1] >= total:
            raise StitchingError("Bildrate oder Frameauswahl ist ungueltig.")
        images, metadata = [], []
        for index in indices:
            if not cap.set(cv2.CAP_PROP_POS_FRAMES, index):
                raise StitchingError("Video kann nicht zum gewaehlten Frame springen.")
            ok, frame = cap.read()
            if not ok or abs(cap.get(cv2.CAP_PROP_POS_FRAMES)-(index+1)) > .5:
                raise StitchingError("Ausgewaehlter Quellframe wurde nicht eindeutig dekodiert.")
            height, width = frame.shape[:2]
            scale = min(1, max_width/width)
            work_width, work_height = max(1, round(width*scale)), max(1, round(height*scale))
            image = cv2.resize(frame, (work_width, work_height), interpolation=cv2.INTER_AREA) if scale < 1 else frame.copy()
            sx, sy = work_width/width, work_height/height
            # OpenCV resize aligns pixel centres, not the outer edges of pixels.
            source_to_work = np.array([[sx, 0, (sx-1)/2], [0, sy, (sy-1)/2], [0, 0, 1.]])
            images.append(image)
            metadata.append(dict(image_id=len(images)-1, source_frame_index=index, video_time_seconds=index/fps,
                original_size=[width, height], working_size=[work_width, work_height],
                source_to_work=source_to_work.tolist(), working_bgr_sha256=hashlib.sha256(image.tobytes()).hexdigest()))
        return images, metadata, dict(fps=fps, total_frames=total)
    finally:
        cap.release()


def save_image(path, image):
    if not cv2.imwrite(str(path), image):
        raise OSError("Bild konnte nicht gespeichert werden: "+str(path))


def write_manifest(output):
    manifest = {path.name: digest(path) for path in sorted(output.iterdir()) if path.is_file() and path.name != "manifest.json"}
    (output/"manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")


def verify_existing(output, provenance):
    try:
        summary = json.loads((output/"summary.json").read_text())
        manifest = json.loads((output/"manifest.json").read_text())
        required = {"summary.json", "transforms.json", "mosaic.png", "footprints.png", "valid_mask.png", "coverage_count.png", "coverage_preview.png"}
        required.update(f"frame_{i:02d}.png" for i in range(summary["images"]))
        required.update(f"matches_{i:02d}.jpg" for i in range(1, summary["images"]))
        if summary["status"] != "completed" or summary["provenance"] != provenance or not required.issubset(manifest):
            raise ValueError("Quellen/Code/Parameter oder Ergebnisdateien passen nicht zum gespeicherten Lauf.")
        for name, expected in manifest.items():
            if Path(name).name != name or digest(output/name) != expected:
                raise ValueError("Ergebnisdatei ist veraendert: "+name)
        return summary
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise StitchingError("Vorhandenen Lauf nicht ueberschreiben: "+str(exc)+" Fuer neue Daten einen neuen --output-dir angeben.") from exc


def create_artifacts(images, metadata, output, config):
    result = stitch_images(images, config)
    output.mkdir(parents=True, exist_ok=True)
    save_image(output/"mosaic.png", result.image)
    save_image(output/"valid_mask.png", (result.coverage > 0).astype(np.uint8)*255)
    save_image(output/"coverage_count.png", result.coverage)
    heat = cv2.applyColorMap(np.uint8(result.coverage/result.coverage.max()*255), cv2.COLORMAP_VIRIDIS)
    heat[result.coverage == 0] = 0
    save_image(output/"coverage_preview.png", heat)
    footprints = result.image.copy()
    for index, (image, matrix) in enumerate(zip(images, result.transforms)):
        polygon = project_points(matrix, corners(image.shape))
        color = tuple(int(x) for x in cv2.applyColorMap(np.array([[round(index*255/max(1,len(images)-1))]], np.uint8), cv2.COLORMAP_TURBO)[0, 0])
        cv2.polylines(footprints, [np.round(polygon).astype(np.int32)], True, color, 2, cv2.LINE_AA)
        position = tuple(np.clip(np.round(polygon.mean(axis=0)), [0, 20], [footprints.shape[1]-90, footprints.shape[0]-10]).astype(int))
        cv2.putText(footprints, f"Bild {index}", position, cv2.FONT_HERSHEY_SIMPLEX, .6, color, 2, cv2.LINE_AA)
        save_image(output/f"frame_{index:02d}.png", image)
    save_image(output/"footprints.png", footprints)
    for index, registration in enumerate(result.registrations, 1):
        save_image(output/f"matches_{index:02d}.jpg", draw_registration(images[index], images[index-1], registration))
    entries = []
    for meta, matrix in zip(metadata, result.transforms):
        entries.append(dict(meta, source_frame_to_map=(matrix @ np.asarray(meta["source_to_work"])).tolist(),
                            working_frame_to_map=matrix.tolist(), map_to_working_frame=np.linalg.inv(matrix).tolist()))
    transforms = dict(schema_version=1, units="map_pixels", axis="upper-left origin; x right; y down",
        georeferenced=False, north_aligned=False, anchor_image_id=0, anchor_to_map=result.anchor_to_map.tolist(),
        canvas_size=result.summary["canvas_size"], frames=entries)
    (output/"transforms.json").write_text(json.dumps(transforms, indent=2)+"\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, help="Eigenes Video statt der verifizierten Parkplatz-Demo")
    parser.add_argument("--frames", help="Kommagetrennte Quellframeindizes, z.B. 0,60,120")
    parser.add_argument("--max-width", type=int, default=960)
    parser.add_argument("--output-dir", type=Path, default=BASE/"test_results/stitching_parking")
    parser.add_argument("--show", action="store_true", help="Karte und Pruefbilder im Qt-Fenster anzeigen")
    parser.add_argument("--gui-check", action="store_true", help="Ansichten offscreen rendern und wieder schliessen")
    options = parser.parse_args()
    if options.gui_check:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    cv2.setNumThreads(1)
    config = StitchingConfig()
    output = options.output_dir.expanduser().resolve()
    source = None
    if options.video:
        video = options.video.expanduser().resolve()
        if not options.frames:
            parser.error("Bei eigenem Video --frames ausdruecklich angeben.")
    else:
        video, source = demo_video()
    try:
        indices = [int(value.strip()) for value in options.frames.split(",")] if options.frames else source["default_frame_indices"]
    except ValueError:
        parser.error("--frames erwartet ganze Zahlen mit Komma getrennt.")
    images, metadata, video_info = extract_frames(video, indices, options.max_width)
    provenance = dict(video_sha256=digest(video), source=source, video_info=video_info,
        frame_indices=indices, max_width=options.max_width, configuration=asdict(config), opencv_version=cv2.__version__,
        code_sha256={name: digest(BASE/name) for name in ("stitching.py", "run_stitching.py", "stitching_viewer.py")})
    # Reuse only byte-verified results with the same input, settings and code.
    if output.exists() and any(output.iterdir()):
        summary = verify_existing(output, provenance)
        print("Vorhandener Stitching-Lauf und Dateipruefsummen verifiziert: "+str(output), flush=True)
        if options.show or options.gui_check:
            from stitching_viewer import show_results
            code = show_results(output, check=options.gui_check)
            if options.gui_check:
                write_manifest(output)
            return code
        return 0
    output.mkdir(parents=True, exist_ok=True)
    try:
        result = create_artifacts(images, metadata, output, config)
    except StitchingError as exc:
        (output/"rejected.json").write_text(json.dumps(dict(status="rejected", provenance=provenance, details=exc.details), indent=2)+"\n")
        raise
    # A separate first-to-last fit checks the chain using the same footage, not ground truth.
    try:
        direct = estimate_pair(images[-1], images[0], config, seed_offset=100)
        chained = np.linalg.inv(result.transforms[0]) @ result.transforms[-1]
        probes = direct.source_points[direct.inlier_mask]
        deltas = np.linalg.norm(project_points(chained, probes)-project_points(direct.homography, probes), axis=1)
        closure = dict(status="available", points=len(probes), median_difference_px=float(np.median(deltas)),
                       p95_difference_px=float(np.percentile(deltas, 95)), scope="separate direct pair versus chained estimates on the same footage; not independent ground truth or surveyed accuracy")
    except StitchingError as exc:
        closure = dict(status="not_available", reason=str(exc))
    summary = dict(status="completed", **result.summary, provenance=provenance,
        pairs=[dict(source_image=i, target_image=i-1, **pair.diagnostics) for i,pair in enumerate(result.registrations,1)],
        chain_consistency=closure, limitations="Planar development mosaic; no orthorectification, surveyed accuracy, GPS, object detection or flight control. Above-ground structures and moving objects may ghost. Held-out matches and chain consistency are internal checks, not independent ground truth.")
    (output/"summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    write_manifest(output)
    print(json.dumps(dict(status=summary["status"], output=str(output), canvas_size=summary["canvas_size"],
        images=len(images), covered_area_relative_to_first=summary["covered_area_relative_to_first"], chain_consistency=closure), indent=2), flush=True)
    if options.show or options.gui_check:
        from stitching_viewer import show_results
        code = show_results(output, check=options.gui_check)
        if options.gui_check:
            write_manifest(output)
        return code
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, StitchingError) as exc:
        raise SystemExit("Stitching konnte nicht ausgefuehrt werden: "+str(exc))
