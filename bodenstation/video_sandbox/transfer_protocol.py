"""Reject drift in the declared first-transfer experiment and its references."""

from pathlib import Path
import math

from reference_evaluation import file_digest, pipeline_digest, validate_annotations


def validate_protocol(plan, directory, annotations=None):
    base = Path(directory)
    if plan.get("schema_version") != 1 or plan.get("canvas_size") != [640, 360]:
        raise ValueError("Unbekanntes Transferprotokoll oder Canvasformat.")
    clip = plan.get("clip", "")
    if not isinstance(clip, str) or not clip.isdigit():
        raise ValueError("Ungueltige Video-ID.")
    if file_digest(base / "testdata" / f"mixkit_{clip}.mp4") != plan.get("video_sha256"):
        raise ValueError("Transfervideo wurde geaendert.")
    if pipeline_digest(base) != plan.get("pipeline_sha256"):
        raise ValueError("Verarbeitung weicht vom eingefrorenen Transferprotokoll ab.")
    if file_digest(base / "reference_evaluation.py") != plan.get("evaluator_sha256"):
        raise ValueError("Auswertungsverfahren wurde geaendert.")
    # The original run uses the predeclared eight-pixel criterion.
    if plan.get("tolerance_px") != 8:
        raise ValueError("Der eingefrorene Transferradius muss 8 Pixel bleiben.")
    variants = plan.get("variants", [])
    if (not isinstance(variants, list) or not variants or
            any(not isinstance(row, dict) or not isinstance(row.get("run_id"), str) for row in variants) or
            len({row["run_id"] for row in variants}) != len(variants)):
        raise ValueError("Transfer-Varianten fehlen oder sind doppelt.")
    for row in variants:
        if (not isinstance(row.get("baseline"), bool) or
                not isinstance(row.get("run_id"), str) or not row["run_id"].replace("_", "").isalnum()):
            raise ValueError("Ungueltige Transfer-Variante.")
        name = row.get("profile", "")
        if not isinstance(name, str) or not name or Path(name).name != name:
            raise ValueError("Ungueltiger Profilname.")
        if file_digest(base / "profiles" / name) != row.get("profile_sha256"):
            raise ValueError("Ein eingefrorenes Transferprofil wurde geaendert.")
    if plan.get("annotation_file") != f"mixkit_{clip}.json":
        raise ValueError("Referenzdatei passt nicht zum Transfervideo.")
    indices = plan.get("sample_indices")
    count = plan.get("frame_count")
    fps = plan.get("fps")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not math.isfinite(fps) or fps <= 0:
        raise ValueError("Ungueltige Bildrate im Transferprotokoll.")
    if (not isinstance(count, int) or isinstance(count, bool) or count <= 0 or
            not isinstance(indices, list) or not indices or
            any(isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < count for i in indices) or
            indices != sorted(set(indices))):
        raise ValueError("Ungueltige eingefrorene Stichprobenframes.")
    if annotations is not None:
        samples = validate_annotations(annotations, plan["video_sha256"], [640, 360], count)
        if [sample["frame_index"] for sample in samples] != indices:
            raise ValueError("Referenzen weichen von den vorher festgelegten Stichproben ab.")
        if plan.get("annotation_sha256") != file_digest(base / "testdata" / "annotations" / plan["annotation_file"]):
            raise ValueError("Transferreferenzen wurden nach ihrer Sperre geaendert oder noch nicht gesperrt.")
