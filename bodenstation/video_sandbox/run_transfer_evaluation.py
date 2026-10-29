"""Reproduce the separately frozen first-transfer check, without parameter tuning."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

from reference_evaluation import (evaluate_references, file_digest, validate_annotations,
                                  validate_run_artifacts, validate_run_provenance)
from run_demo import get_video, write_csv
from run_evaluation import evidence_images, read_csv
from transfer_protocol import validate_protocol
from transfer_snapshot import create_snapshot

BASE_DIR = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--seal-references", action="store_true",
                        help="Referenzhash vor dem ersten Detektorlauf einmalig im Protokoll festhalten")
    parser.add_argument("--gui-check", action="store_true", help="Zusaetzlich den Qt-Worker pruefen")
    options = parser.parse_args()
    if options.seal_references and (options.refresh or options.gui_check):
        parser.error("Referenzen separat vor dem ersten Verarbeitungslauf sperren.")
    plan_path = BASE_DIR / "testdata/transfer_protocol.json"
    plan = json.loads(plan_path.read_text())
    protocol_sha = file_digest(plan_path)
    video, source = get_video(plan["clip"])
    validate_protocol(plan, BASE_DIR)
    import cv2
    capture = cv2.VideoCapture(str(video))
    count, fps = int(capture.get(cv2.CAP_PROP_FRAME_COUNT)), capture.get(cv2.CAP_PROP_FPS)
    capture.release()
    if count != plan["frame_count"] or abs(fps-plan["fps"]) > 1e-9:
        raise ValueError("Video-Metadaten weichen vom eingefrorenen Protokoll ab.")
    annotation_path = BASE_DIR / "testdata/annotations" / plan["annotation_file"]
    annotations = json.loads(annotation_path.read_text())
    if options.seal_references:
        if plan.get("annotation_sha256") is not None:
            raise ValueError("Referenzen sind bereits gesperrt; die erste Pruefung wird nicht ueberschrieben.")
        samples = validate_annotations(annotations, plan["video_sha256"], [640, 360], count)
        if [sample["frame_index"] for sample in samples] != plan["sample_indices"]:
            raise ValueError("Referenzframes weichen vom vorab festgelegten Plan ab.")
        plan["annotation_sha256"] = file_digest(annotation_path)
        plan["references_locked_before_detector_run_utc"] = datetime.now(timezone.utc).isoformat()
        plan_path.write_text(json.dumps(plan, indent=2)+"\n")
        print("Referenzen gesperrt; kein Detektorlauf ausgefuehrt.")
        return 0
    validate_protocol(plan, BASE_DIR, annotations)
    output = BASE_DIR / "test_results/transfer_evaluation"
    output.mkdir(parents=True, exist_ok=True)
    results = []
    for variant in plan["variants"]:
        name = variant["run_id"]
        run_dir = output / "runs" / name
        if options.refresh:
            print(f"Transferpruefung {name} ...", flush=True)
            command = [sys.executable, str(BASE_DIR / "run_demo.py"), "--clip", plan["clip"],
                       "--profile", str(BASE_DIR / "profiles" / variant["profile"]),
                       "--output-dir", str(run_dir)]
            if variant["baseline"]:
                command.append("--baseline")
            with (output / f"{name}.log").open("w") as log:
                subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
        summary = json.loads((run_dir / "summary.json").read_text())
        validate_run_provenance(summary, plan["video_sha256"], variant["profile_sha256"], plan["pipeline_sha256"])
        validate_run_artifacts(summary, run_dir)
        if (summary["frames_decoded"] != count or summary["canvas_size"] != [640, 360] or
                abs(summary["fps"]-fps) > 1e-9 or
                summary["association_mode"] != ("largest_candidate" if variant["baseline"] else "temporal_tracking")):
            raise ValueError("Laufmetadaten passen nicht zur Transfer-Variante.")
        frames = read_csv(run_dir / "frames.csv")
        metrics, comparisons = evaluate_references(read_csv(run_dir / "measurements.csv"), frames,
            annotations, plan["video_sha256"], [640, 360], count, fps, plan["tolerance_px"])
        metrics["limitation"] = plan["scope"]
        write_csv(output / f"{name}_comparisons.csv", comparisons)
        evidence_images(video, annotations["samples"], comparisons, output / "images" / name)
        results.append(dict(variant, metrics=metrics, tracking_states=summary["tracking_states"],
                            candidate_count_histogram=dict(Counter(row["candidate_count"] for row in frames)),
                            summary_sha256=file_digest(run_dir / "summary.json"), artifacts=summary["artifacts"]))
    if options.gui_check:
        print("Pruefe Transferaufnahme mit Qt-Worker ...", flush=True)
        with (output / "gui.log").open("w") as log:
            subprocess.run([sys.executable, str(BASE_DIR / "run_demo.py"), "--clip", plan["clip"],
                "--profile", str(BASE_DIR / "profiles/mixkit_1911_hull.json"), "--gui-check",
                "--output-dir", str(output / "gui")], check=True, stdout=log, stderr=subprocess.STDOUT)
        gui = json.loads((output / "gui/gui_check.json").read_text())
        offline = next(row for row in results if row["run_id"] == "tracking_hull")
        if (not gui["finished"] or gui["frames"] != count or
                gui["measurements"] != offline["metrics"]["measurement_frames"] or
                gui["tracking_states"] != offline["tracking_states"]):
            raise ValueError("GUI- und Offline-Ergebnis unterscheiden sich.")
        proof = dict(protocol_sha256=protocol_sha, gui_check_sha256=file_digest(output / "gui/gui_check.json"),
                     screenshot_sha256=file_digest(output / "gui/gui.png"))
        (output / "gui/verification.json").write_text(json.dumps(proof, indent=2)+"\n")
    gui_proof = None
    if (output / "gui/verification.json").exists():
        gui_proof = json.loads((output / "gui/verification.json").read_text())
        if gui_proof != dict(protocol_sha256=protocol_sha,
                gui_check_sha256=file_digest(output / "gui/gui_check.json"),
                screenshot_sha256=file_digest(output / "gui/gui.png")):
            raise ValueError("GUI-Pruefnachweis ist veraltet oder veraendert.")
    validate_protocol(plan, BASE_DIR, annotations)
    if file_digest(plan_path) != protocol_sha:
        raise ValueError("Transferprotokoll wurde waehrend des Laufs geaendert.")
    create_snapshot(BASE_DIR, output / "frozen_source.zip")
    report = dict(schema_version=1, protocol=plan, protocol_sha256=protocol_sha, source=source,
                  runner_sha256=file_digest(Path(__file__)), protocol_validator_sha256=file_digest(BASE_DIR / "transfer_protocol.py"),
                  gui_validation=gui_proof, snapshot_sha256=file_digest(output / "frozen_source.zip"),
                  runs=results)
    (output / "summary.json").write_text(json.dumps(report, indent=2)+"\n")
    lines = ["# Erster Transfercheck: bisher unbenutzte Aufnahme", "",
        f"Quelle: [{source['title']}]({source['page']}). {count} Frames bei {fps:.5f} fps, Canvas 640 x 360.", "",
        "Vier Varianten mit unveraenderten Profilen aus dem Wellenvideo; Zuordnungsradius 8 Pixel. "
        "Stichprobenframes und Verarbeitung wurden vor der Rohbildsichtung lokal protokolliert, "
        "die visuell gesetzten Referenzen vor dem ersten Detektorlauf mit SHA-256 gesperrt. "
        "Das ist eine lokale Prozessdokumentation, keine externe Versiegelung oder menschlich unabhaengige Pruefung.", "",
        "| Variante | Treffer | Fehlposition | Fehlend | RMS px | Frames mit Rohkandidat | Frames mit Messung |",
        "|---|---:|---:|---:|---:|---:|---:|"]
    for result in results:
        m = result["metrics"]
        rms = f"{m['position_error_rms_px']:.2f}" if m["position_error_rms_px"] is not None else "—"
        lines.append(f"| {result['run_id']} | {m['matched']} | {m['mislocalized']} | {m['missed']} | {rms} | "
                     f"{m['raw_detection_frames']} / {count} | {m['measurement_frames']} / {count} |")
    color = next(row for row in results if row["run_id"] == "tracking_color")["metrics"]
    hull = next(row for row in results if row["run_id"] == "tracking_hull")["metrics"]
    if color["position_error_rms_px"] is not None and hull["position_error_rms_px"] is not None:
        lines += ["", f"Farbfilter mit Tracking: {color['position_error_rms_px']:.2f} Pixel RMS; "
            f"mit Rumpfschaetzung: {hull['position_error_rms_px']:.2f} Pixel RMS. "
            "Die Rumpfschaetzung ist auf diesem Clip nicht genauer. Sie bleibt eine optionale "
            "Versuchsfunktion; aus der Verbesserung am Entwicklungsclip folgt kein allgemeiner Vorteil."]
    lines += ["", "RMS umfasst alle sichtbaren Stichproben mit Messung, auch Fehlpositionen. "
        "Ohne Messung wird kein Positionsfehler erfunden. Alle zwoelf Referenzbilder zeigen das Ziel; "
        "Fehlalarme bei Abwesenheit sind mit diesem Clip nicht beurteilbar. Die ungefaehren "
        "Rumpfboxen stammen aus Codex-Rohbildsichtung (geschaetzte Unsicherheit 3 Pixel). "
        "Ein einzelner neuer Clip belegt keine allgemeine Genauigkeit. Die Kamera bewegt sich; "
        "alle Kartenwerte sind Bildpixel ohne Stabilisierung, keine reale Bodenbahn.", "",
        "## Einzelbelege", ""]
    for result in results:
        name = result["run_id"]
        lines.append(f"- {name}: [Einzelwerte]({name}_comparisons.csv), "
                     f"[Kontrollbilder](images/{name}/contact_sheet.jpg), [Lauf](runs/{name}/summary.json). "
                     f"Tracking-Zustaende: `{result['tracking_states']}`.")
    lines += ["", "Reproduktion: `python run_transfer_evaluation.py --refresh --gui-check`. "
        "Ohne `--refresh` werden vorhandene Laeufe und ihre Pruefsummen kontrolliert. "
        "Aenderungen an Verarbeitung, Profilen oder gesperrten Referenzen werden abgewiesen; "
        "eine spaetere Anpassung braucht einen neuen Entwicklungsversuch mit eigener Kennzeichnung.", "",
        "[Eingefrorener Quellstand](frozen_source.zip) mit Dateipruefsummen und Replay-Anleitung: "
        "Das Archiv in einen eigenen Ordner entpacken, die Abhaengigkeiten installieren und dort "
        "den Transferlauf starten. Das Video wird anhand seiner dokumentierten Pruefsumme heruntergeladen. "
        "So bleibt dieser Versuch auch nach weiteren Codeaenderungen reproduzierbar.", ""]
    if gui_proof:
        lines += ["GUI-Lauf: vollstaendige Quellframes, Messpunktzahl und Tracking-Zustaende stimmen "
                  "mit dem Offline-Lauf ueberein. [Pruefdatei](gui/verification.json), "
                  "[GUI-Protokoll](gui/gui_check.json), [Bildschirmabbild](gui/gui.png).", ""]
    (output / "REPORT.md").write_text("\n".join(lines))
    print(f"Transferbericht: {output / 'REPORT.md'}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Transferpruefung abgebrochen: {exc}")
