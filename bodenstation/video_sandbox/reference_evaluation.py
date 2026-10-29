"""Source-bound sparse-reference evaluation, separate from detection/tracking."""

import hashlib
import math
from pathlib import Path
from statistics import fmean


PIPELINE_FILES = ("video_file_receiver.py", "classic_settings.py", "classic_tracking.py",
                  "planar_calibration.py", "planar_map.py", "run_demo.py", "hull_refinement.py")


def file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024*1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pipeline_digest(directory):
    digest = hashlib.sha256()
    for name in PIPELINE_FILES:
        digest.update(name.encode()+b"\0"+Path(directory, name).read_bytes()+b"\0")
    return digest.hexdigest()


def validate_run_provenance(summary, video_sha256, profile_sha256, pipeline_sha256):
    expected = {"video_sha256": video_sha256, "profile_sha256": profile_sha256,
                "pipeline_sha256": pipeline_sha256}
    if summary.get("provenance") != expected:
        raise ValueError("Ergebnislauf ist veraltet oder gehoert zu anderem Video/Profil/Code; mit --refresh neu berechnen.")


def validate_run_artifacts(summary, directory):
    artifacts = summary.get("artifacts")
    if not isinstance(artifacts, dict) or not {"measurements.csv", "frames.csv", "annotated.mp4"}.issubset(artifacts):
        raise ValueError("Pruefsummen der Ergebnisdateien fehlen; --refresh erforderlich.")
    for name, digest in artifacts.items():
        if Path(name).name != name or file_digest(Path(directory, name)) != digest:
            raise ValueError("Ergebnisdateien wurden veraendert oder passen nicht zum Lauf; --refresh erforderlich.")


def _number(value, name):
    if isinstance(value, bool):
        raise ValueError(f"{name}: Zahl erforderlich.")
    try:
        result = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{name}: Zahl erforderlich.") from exc
    if not math.isfinite(result):
        raise ValueError(f"{name}: endlicher Wert erforderlich.")
    return result


def _integer(value, name):
    result = _number(value, name)
    if result != int(result):
        raise ValueError(f"{name}: ganze Zahl erforderlich.")
    return int(result)


def validate_annotations(data, video_sha256, canvas_size, frame_count):
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("Unbekanntes Referenzformat.")
    if data.get("video_sha256") != video_sha256 or data.get("canvas_size") != list(canvas_size):
        raise ValueError("Referenzen gehoeren zu einer anderen Videoquelle oder Canvasgroesse.")
    if data.get("point_definition") != "hull_bbox_bottom_center":
        raise ValueError("Nicht unterstuetzte Messpunktdefinition.")
    if not isinstance(data.get("annotator"), str) or not data["annotator"].strip():
        raise ValueError("Die Herkunft der Referenzmarkierungen fehlt.")
    if not isinstance(data.get("samples"), list) or not data["samples"]:
        raise ValueError("Mindestens eine manuell markierte Stichprobe erforderlich.")
    result, indices = [], set()
    for sample in data["samples"]:
        if not isinstance(sample, dict):
            raise ValueError("Ungueltige Referenzzeile.")
        index = _integer(sample.get("frame_index"), "Quellframe")
        if index in indices or not 0 <= index < frame_count:
            raise ValueError("Doppelter Quellframe oder Referenz ausserhalb des Videos.")
        indices.add(index)
        visibility = sample.get("visibility")
        if visibility not in ("visible", "absent", "uncertain"):
            raise ValueError("Sichtbarkeit muss visible, absent oder uncertain sein.")
        row = {"frame_index": index, "visibility": visibility, "notes": str(sample.get("notes", ""))}
        if visibility == "visible":
            bbox = sample.get("bbox")
            if not isinstance(bbox, list) or len(bbox) != 4:
                raise ValueError("Sichtbare Ziele brauchen eine manuell markierte Rumpfbox.")
            x, y, width, height = [_number(value, "Referenzbox") for value in bbox]
            if x < 0 or y < 0 or width <= 0 or height <= 0 or x+width > canvas_size[0] or y+height > canvas_size[1]:
                raise ValueError("Referenzbox liegt ausserhalb des Canvas oder hat keine Flaeche.")
            row.update(bbox=[x, y, width, height], reference_x=x+width/2, reference_y=y+height)
        elif sample.get("bbox") is not None:
            raise ValueError("Bei absent/uncertain darf keine auswertbare Box angegeben sein.")
        result.append(row)
    return sorted(result, key=lambda row: row["frame_index"])


def evaluate_references(measurements, frames, annotations, video_sha256, canvas_size,
                        frame_count, fps, tolerance_px=8.):
    tolerance_px = _number(tolerance_px, "Zuordnungsradius")
    if tolerance_px <= 0 or not math.isfinite(fps) or fps <= 0 or frame_count <= 0:
        raise ValueError("Positive Bildrate, Framezahl und Zuordnungsradius erforderlich.")
    samples = validate_annotations(annotations, video_sha256, canvas_size, frame_count)
    measured = {}
    for row in measurements:
        index = _integer(row.get("frame_index"), "Messframe")
        if index in measured or not 0 <= index < frame_count:
            raise ValueError("Messframes sind doppelt oder ausserhalb des Videos; nur einzelne Durchlaeufe auswerten.")
        point = tuple(_number(row.get(key), key) for key in ("measurement_x", "measurement_y"))
        if any(value < 0 or value > bound for value, bound in zip(point, canvas_size)):
            raise ValueError("Messpunkt ausserhalb des Canvas.")
        measured[index] = (point, row.get("track_id", ""))
        if abs(_number(row.get("video_time_seconds"), "Messzeit")-index/fps) > 1e-6:
            raise ValueError("Messzeit und Quellframe passen nicht zusammen.")
    protocol, raw_frames, gap, longest_gap = {}, 0, 0, 0
    for row in frames:
        index = _integer(row.get("frame_index"), "Protokollframe")
        if index in protocol or not 0 <= index < frame_count:
            raise ValueError("Frameprotokoll enthaelt doppelte oder ungueltige Quellframes.")
        if abs(_number(row.get("video_time_seconds"), "Videozeit")-index/fps) > 1e-6:
            raise ValueError("Videozeit und Quellframe passen nicht zusammen.")
        flag = _integer(row.get("measured"), "Messstatus")
        if flag not in (0, 1) or bool(flag) != (index in measured):
            raise ValueError("Mess-CSV und Frameprotokoll widersprechen sich.")
        if flag:
            point = tuple(_number(row.get(key), key) for key in ("measurement_x", "measurement_y"))
            if math.dist(point, measured[index][0]) > 1e-6:
                raise ValueError("Messpunkte in CSV und Frameprotokoll widersprechen sich.")
        elif any(row.get(key) not in (None, "") for key in ("measurement_x", "measurement_y")):
            raise ValueError("Frame ohne Messung enthaelt trotzdem einen Messpunkt.")
        count = _integer(row.get("candidate_count"), "Kandidatenzahl")
        if count < 0 or (flag and count == 0):
            raise ValueError("Kandidatenzahl passt nicht zum Messstatus.")
        raw_frames += count > 0
        protocol[index] = row
    if len(protocol) != frame_count:
        raise ValueError("Frameprotokoll ist unvollstaendig; fehlende Frames werden nicht still uebersprungen.")
    for index in range(frame_count):
        gap = 0 if index in measured else gap+1
        longest_gap = max(longest_gap, gap)
    counts = dict(matched=0, mislocalized=0, missed=0, false_positive=0, correct_absence=0, excluded=0)
    comparisons, errors = [], []
    for sample in samples:
        index = sample["frame_index"]
        prediction = measured.get(index)
        error = None
        if sample["visibility"] == "uncertain":
            outcome = "excluded"
        elif sample["visibility"] == "absent":
            outcome = "false_positive" if prediction else "correct_absence"
        elif prediction is None:
            outcome = "missed"
        else:
            error = math.dist(prediction[0], (sample["reference_x"], sample["reference_y"]))
            errors.append(error)
            outcome = "matched" if error <= tolerance_px else "mislocalized"
        counts[outcome] += 1
        comparisons.append({"frame_index": index, "video_time_seconds": index/fps,
            "visibility": sample["visibility"], "reference_x": sample.get("reference_x"),
            "reference_y": sample.get("reference_y"), "measurement_x": prediction[0][0] if prediction else None,
            "measurement_y": prediction[0][1] if prediction else None,
            "track_id": prediction[1] if prediction else None, "error_px": error, "outcome": outcome,
            "notes": sample["notes"]})
    tp = counts["matched"]
    fp = counts["mislocalized"]+counts["false_positive"]
    fn = counts["mislocalized"]+counts["missed"]
    precision = tp/(tp+fp) if tp+fp else None
    recall = tp/(tp+fn) if tp+fn else None
    f1 = (2*precision*recall/(precision+recall) if precision+recall else 0.) if precision is not None and recall is not None else None
    metrics = {"sample_count": len(samples), "tolerance_px": tolerance_px, **counts,
        "precision": precision, "recall": recall, "f1": f1,
        "position_error_mean_px": fmean(errors) if errors else None,
        "position_error_rms_px": math.sqrt(fmean(error*error for error in errors)) if errors else None,
        "position_error_max_px": max(errors) if errors else None,
        "frames": frame_count, "raw_detection_frames": raw_frames, "measurement_frames": len(measured),
        "longest_measurement_gap_frames": longest_gap, "longest_measurement_gap_seconds": longest_gap/fps,
        "limitation": "Sparse manual visual references on development videos; not dense or independent real-world ground truth."}
    return metrics, comparisons
