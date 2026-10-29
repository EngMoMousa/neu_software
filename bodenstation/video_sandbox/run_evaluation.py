"""Rebuild or validate the fixed development-video comparison, with sparse references."""

import argparse
import csv
import json
import math
import subprocess
import sys
from pathlib import Path

from reference_evaluation import (evaluate_references, file_digest, pipeline_digest,
                                  validate_run_provenance, validate_run_artifacts)
from run_demo import get_video, write_csv

BASE_DIR = Path(__file__).resolve().parent
RUNS = (
    ("sailboat_detection", "50185", "mixkit_50185.json", True, "Segelboot: Detektion"),
    ("sailboat_tracking", "50185", "mixkit_50185.json", False, "Segelboot: Tracking"),
    ("waves_white_detection", "1911", "mixkit_1911_white.json", True, "Wellen: alter Weissfilter"),
    ("waves_color_detection", "1911", "mixkit_1911.json", True, "Wellen: Farbfilter ohne Tracking"),
    ("waves_color_tracking", "1911", "mixkit_1911.json", False, "Wellen: Farbfilter mit Tracking"),
    ("waves_hull_detection", "1911", "mixkit_1911_hull.json", True, "Wellen: lokale Rumpfschaetzung"),
    ("waves_hull_tracking", "1911", "mixkit_1911_hull.json", False, "Wellen: Rumpfschaetzung mit Tracking"),
)


def read_csv(path):
    with Path(path).open(newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))


def evidence_images(video, samples, comparisons, directory):
    import cv2
    import numpy as np
    from video_file_receiver import fit_frame_to_canvas
    directory.mkdir(parents=True, exist_ok=True)
    capture = cv2.VideoCapture(str(video))
    tiles = []
    try:
        for sample, comparison in zip(sorted(samples, key=lambda row: row["frame_index"]), comparisons):
            index = sample["frame_index"]
            capture.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, raw = capture.read()
            if not ok or abs(capture.get(cv2.CAP_PROP_POS_FRAMES)-(index+1)) > .1:
                raise ValueError("Kontrollbild konnte nicht eindeutig zum Quellframe gelesen werden.")
            image = fit_frame_to_canvas(raw, 640, 360)
            reference = comparison["reference_x"]
            if reference is not None:
                x, y, width, height = sample["bbox"]
                cv2.rectangle(image, (round(x), round(y)), (round(x+width), round(y+height)), (255, 190, 0), 1)
                point = (round(reference), round(comparison["reference_y"]))
                cv2.drawMarker(image, point, (255, 190, 0), cv2.MARKER_CROSS, 12, 2)
            if comparison["measurement_x"] is not None:
                point = (round(comparison["measurement_x"]), round(comparison["measurement_y"]))
                cv2.circle(image, point, 4, (0, 140, 255), 2)
            tile = np.full((400, 640, 3), 245, dtype=np.uint8)
            tile[:360] = image
            error = f"{comparison['error_px']:.2f} px" if comparison["error_px"] is not None else "n/a"
            cv2.putText(tile, f"Frame {index}: {comparison['outcome']} | Fehler {error}",
                        (8, 380), cv2.FONT_HERSHEY_SIMPLEX, .48, (30, 30, 30), 1)
            cv2.putText(tile, "Cyan: manuelle Rumpfreferenz | Orange: Messpunkt", (8, 395),
                        cv2.FONT_HERSHEY_SIMPLEX, .35, (30, 30, 30), 1)
            cv2.imwrite(str(directory / f"frame_{index:06d}.png"), tile)
            tiles.append(tile)
        if len(tiles) % 2:
            tiles.append(np.full_like(tiles[0], 245))
        contact = np.vstack([np.hstack(tiles[i:i+2]) for i in range(0, len(tiles), 2)])
        cv2.imwrite(str(directory / "contact_sheet.jpg"), contact)
    finally:
        capture.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Alle Varianten und die synthetische Kalibrierung neu ausfuehren")
    parser.add_argument("--tolerance-px", type=float, default=8., help="Positions-Zuordnungsradius im 640x360-Canvas")
    parser.add_argument("--annotations-dir", default=str(BASE_DIR / "testdata" / "annotations"),
                        help="Referenzordner mit mixkit_50185.json und mixkit_1911.json")
    options = parser.parse_args()
    if not math.isfinite(options.tolerance_px) or options.tolerance_px <= 0:
        parser.error("--tolerance-px muss positiv und endlich sein")
    import cv2
    output = BASE_DIR / "test_results" / "reference_evaluation"
    output.mkdir(parents=True, exist_ok=True)
    code_sha = pipeline_digest(BASE_DIR)
    results = []
    reference_sets = {}
    for run_id, clip, profile_name, baseline, title in RUNS:
        run_dir = output / "runs" / run_id
        profile = BASE_DIR / "profiles" / profile_name
        video, _ = get_video(clip)
        if options.refresh:
            print(f"Berechne {title} ...", flush=True)
            command = [sys.executable, str(BASE_DIR / "run_demo.py"), "--clip", clip,
                       "--profile", str(profile), "--output-dir", str(run_dir)]
            if baseline:
                command.append("--baseline")
            with (output / f"{run_id}.log").open("w", encoding="utf-8") as log:
                subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
        summary_path = run_dir / "summary.json"
        if not summary_path.exists():
            raise ValueError(f"Ergebnislauf {run_id} fehlt; zuerst --refresh ausfuehren.")
        run_summary = json.loads(summary_path.read_text())
        digest = file_digest(video)
        validate_run_provenance(run_summary, digest, file_digest(profile), code_sha)
        validate_run_artifacts(run_summary, run_dir)
        capture = cv2.VideoCapture(str(video))
        fps, count = capture.get(cv2.CAP_PROP_FPS), int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        capture.release()
        if run_summary["frames_decoded"] != count or run_summary["canvas_size"] != [640, 360] or abs(run_summary["fps"]-fps) > 1e-9:
            raise ValueError("Laufmetadaten passen nicht zur Eingabe.")
        annotation_file = Path(options.annotations_dir).expanduser().resolve() / f"mixkit_{clip}.json"
        annotations = json.loads(annotation_file.read_text())
        reference_sets[clip] = {"samples": len(annotations["samples"]),
            "uncertain": sum(sample["visibility"] == "uncertain" for sample in annotations["samples"]),
            "annotator": annotations["annotator"], "annotation_sha256": file_digest(annotation_file)}
        metrics, comparisons = evaluate_references(read_csv(run_dir / "measurements.csv"), read_csv(run_dir / "frames.csv"),
            annotations, digest, [640, 360], count, fps, options.tolerance_px)
        write_csv(output / f"{run_id}_comparisons.csv", comparisons)
        evidence_images(video, annotations["samples"], comparisons, output / "images" / run_id)
        results.append({"run_id": run_id, "title": title, "metrics": metrics,
                        "annotation_sha256": file_digest(annotation_file), "annotator": annotations["annotator"],
                        "profile_sha256": file_digest(profile), "source_sha256": digest,
                        "run_summary_sha256": file_digest(summary_path), "artifacts": run_summary["artifacts"],
                        "effective_classic_parameters": run_summary["effective_classic_parameters"],
                        "processing_ms_median": run_summary["pipeline_ms_median"]})
    if options.refresh:
        print("Pruefe synthetische Kalibrierung ...", flush=True)
        with (output / "calibration.log").open("w", encoding="utf-8") as log:
            subprocess.run([sys.executable, str(BASE_DIR / "run_calibration_demo.py")], check=True,
                           stdout=log, stderr=subprocess.STDOUT)
    calibration_dir = BASE_DIR / "test_results" / "planar_calibration"
    calibration_summary = json.loads((calibration_dir / "summary.json").read_text())
    expected_calibration_provenance = {"video_sha256": file_digest(calibration_dir / "synthetic_plane.mp4"),
        "calibration_sha256": file_digest(calibration_dir / "calibration.json"), "pipeline_sha256": code_sha,
        "generator_sha256": file_digest(BASE_DIR / "run_calibration_demo.py")}
    if calibration_summary.get("provenance") != expected_calibration_provenance:
        raise ValueError("Synthetischer Kalibrierungslauf ist veraltet; --refresh erforderlich.")
    validate_run_artifacts(calibration_summary, calibration_dir)
    report_data = {"schema_version": 1, "pipeline_sha256": code_sha,
        "evaluator_sha256": file_digest(BASE_DIR / "reference_evaluation.py"), "tolerance_px": options.tolerance_px,
        "report_generator_sha256": file_digest(Path(__file__)),
        "reference_sets": reference_sets,
        "runs": results, "synthetic_calibration": calibration_summary}
    (output / "summary.json").write_text(json.dumps(report_data, indent=2)+"\n", encoding="utf-8")
    lines = ["# Referenzauswertung der Video-Sandbox", "",
        f"Zuordnungsradius: **{options.tolerance_px:g} Pixel** im 640 x 360 Canvas. "
        "Dies ist ein Beispielkriterium fuer den Softwarevergleich, kein vereinbartes Abnahmekriterium.", "",
        f"{sum(item['samples'] for item in reference_sets.values())} visuell gesetzte Entwicklungs-Stichproben "
        f"aus {len(reference_sets)} Videos; {sum(item['uncertain'] for item in reference_sets.values())} "
        "als nicht beurteilbar markierte Stichproben werden ausgeschlossen. "
        "Die Markierungen stammen aus Rohbildern ohne Detektions-Overlay. Die Herkunft und angegebene "
        "Unsicherheit stehen in den jeweiligen Referenzdateien; es sind keine dichten oder vermessenen Ground-Truth-Daten.", "",
        "| Variante | Treffer | Position verfehlt | Messung fehlt | Falsch bei Abwesenheit | Abwesenheit korrekt | Ausgeschlossen | Praezision | Recall | RMS [px] |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    def percent(value):
        return f"{100*value:.1f} %" if value is not None else "—"
    for result in results:
        m = result["metrics"]
        rms = f"{m['position_error_rms_px']:.2f}" if m["position_error_rms_px"] is not None else "—"
        lines.append(f"| {result['title']} | {m['matched']} | {m['mislocalized']} | {m['missed']} | "
                     f"{m['false_positive']} | {m['correct_absence']} | {m['excluded']} | "
                     f"{percent(m['precision'])} | {percent(m['recall'])} | {rms} |")
    lines += ["", "Ein Treffer liegt nur vor, wenn das Ziel sichtbar ist und der Messpunkt im Zuordnungsradius "
        "zur unteren Mitte der manuell markierten sichtbaren Rumpfbox liegt. Eine vorhandene Messung ausserhalb "
        "dieses Radius zaehlt als falsche Lokalisierung und geht sowohl in FP als auch FN ein. "
        "Der RMS-Wert umfasst alle sichtbaren Stichproben mit Messung, einschliesslich der Fehlpositionen. "
        "Fehlende Messungen haben keinen erfundenen Positionsfehler. Initiale Bestaetigungsframes werden "
        "als fehlende Messungen mitgezaehlt, wenn sie referenziert sind.", "",
        "Die Farbkontur kann nur einen Teil des Rumpfs erfassen. Ein richtiger Objektkandidat ist daher "
        "noch kein Nachweis fuer einen korrekten Rumpf- oder Bodenkontaktpunkt. Die getrennten Varianten "
        "machen den Einfluss des Farbfilters und die Erfassungsverzoegerung des Trackers sichtbar.", "",
        "Die lokale Rumpfschaetzung ist ein auf diesen Entwicklungsbildern erprobtes Zusatzverfahren. "
        "Sie erweitert den Farbkandidaten anhand des lokalen Lab-Hintergrundmodells. Am Suchrand "
        "auslaufende Komponenten werden auf der betreffenden Seite auf die Farbbox begrenzt. "
        "Das kann Kielwasser begrenzen, aber auch echte Rumpfteile abschneiden. Violett zeigt die "
        "geschaetzte Messbox; CSV-Dateien erhalten Farb-Messpunkt, Messbox und refinement_status. "
        "Die Zuordnung im Tracker verwendet weiterhin ausschliesslich die urspruengliche Farbkontur. "
        "Eine vollstaendige Silhouette oder ein physikalischer Bodenkontakt ist damit nicht nachgewiesen.", "",
        "## Pruefbare Einzelvergleiche", ""]
    for result in results:
        run_id = result["run_id"]
        lines.append(f"- {result['title']}: [Einzelwerte]({run_id}_comparisons.csv), "
                     f"[Kontrollbilder](images/{run_id}/contact_sheet.jpg), "
                     f"[Laufmetadaten](runs/{run_id}/summary.json).")
    c = calibration_summary
    lines += ["", "## Kalibrierung", "",
        f"Aktueller synthetischer Lauf: {c['frames']} Frames, {c['measurements']} transformierte Messungen, "
        f"RMS {c['trajectory_error_rms_m']:.5f} synthetische Meter. "
        "Die bekannten simulierten Referenzen belegen den Rechenweg; daraus folgt keine reale Messgenauigkeit. "
        "Die Internetvideo-Vergleiche bleiben in Pixeln.", "",
        "## Reproduktion und Grenzen", "",
        "`bash run_evaluation.sh --refresh` berechnet alle Varianten neu; ohne `--refresh` werden "
        "nur aktuelle, quell-, profil- und codegebundene Laeufe akzeptiert. "
        "Pruefsummen der Referenzen, Profile und Implementierung stehen in `summary.json`. "
        "Die nachgeschaltete Auswertung verwendet die eingefrorenen Referenzdateien; sie passt keine Parameter an.", "",
        "Alle Videos wurden bereits zur Entwicklung verwendet. Die Stichprobenmetrik darf nicht "
        "als allgemeine Erkennungsgenauigkeit ausgegeben werden. Fuer einen Abgabenachweis fehlen weiterhin "
        "zusaetzliche unabhaengige Videos, eine menschliche Gegenpruefung der Rumpfreferenzen "
        "und vermessene reale Bodenreferenzen. Die Laufzeiten messen nur Verarbeitung/Zuordnung/Protokollierung "
        "und enthalten weder Video-I/O noch die vollstaendige GUI.", ""]
    (output / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Auswertung: {output / 'REPORT.md'}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Auswertung abgebrochen: {exc}")
