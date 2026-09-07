"""Erzeugt ein Uebergabepaket: nur Quellcode, Konfiguration und Dokumentation.

Ausgeschlossen werden alle Dateien, die sich wiederherstellen oder neu laden
lassen: Videos, Aufnahmen, Modellgewichte, virtuelle Umgebungen, node_modules,
Python-Caches und Git-Interna. Was fehlt und wie es zurueckkommt, steht in
UEBERGABE.md.

Aufruf:
    python make_uebergabe.py
    python make_uebergabe.py --ziel D:\\pfad\\zum\\paket --kein-zip
"""

import argparse
import shutil
import zipfile
from datetime import date
from fnmatch import fnmatch
from pathlib import Path

QUELLE = Path(__file__).resolve().parent

# Ordner, die komplett wegfallen.
ORDNER_AUS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".claude",
    ".agents",
    ".pytest_cache",
    ".ruff_cache",
}

# Dateimuster, die wegfallen.
DATEIEN_AUS = [
    "*.pyc", "*.pyo",
    "*.mp4", "*.avi", "*.mov", "*.mkv", "*.webm",
    "*.pt", "*.onnx", "*.engine", "*.weights",
    "*.zip", "*.7z",
    "logs_*.txt",
    "gui_check.png",
    "classic_overlay_check.png",
    "map_check.png",
    "Thumbs.db",
    ".DS_Store",
]


def ist_ausgeschlossen(pfad: Path) -> bool:
    if any(teil in ORDNER_AUS for teil in pfad.parts):
        return True
    return any(fnmatch(pfad.name, muster) for muster in DATEIEN_AUS)


def sammle():
    behalten, verworfen = [], []
    for pfad in QUELLE.rglob("*"):
        if not pfad.is_file():
            continue
        relativ = pfad.relative_to(QUELLE)
        (verworfen if ist_ausgeschlossen(relativ) else behalten).append((relativ, pfad.stat().st_size))
    behalten.sort()
    return behalten, verworfen


def kopiere(dateien, ziel: Path):
    if ziel.exists():
        shutil.rmtree(ziel)
    for relativ, _ in dateien:
        zielpfad = ziel / relativ
        zielpfad.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(QUELLE / relativ, zielpfad)


def packe(dateien, ziel: Path, archiv: Path):
    with zipfile.ZipFile(archiv, "w", zipfile.ZIP_DEFLATED) as zf:
        for relativ, _ in dateien:
            zf.write(ziel / relativ, Path(ziel.name) / relativ)


def mb(byte_zahl):
    return byte_zahl / 1024 / 1024


def main():
    parser = argparse.ArgumentParser(description="Uebergabepaket ohne Medien erzeugen.")
    parser.add_argument(
        "--ziel",
        default=str(QUELLE.parent / f"neu_software_uebergabe_{date.today():%Y%m%d}"),
        help="Zielordner fuer das Paket.",
    )
    parser.add_argument("--kein-zip", action="store_true", help="Kein ZIP erzeugen.")
    args = parser.parse_args()

    ziel = Path(args.ziel).resolve()
    behalten, verworfen = sammle()

    kopiere(behalten, ziel)

    summe_behalten = sum(groesse for _, groesse in behalten)
    summe_verworfen = sum(groesse for _, groesse in verworfen)

    print(f"Paket: {ziel}")
    print(f"  uebernommen : {len(behalten):4d} Dateien  {mb(summe_behalten):8.2f} MB")
    print(f"  weggelassen : {len(verworfen):4d} Dateien  {mb(summe_verworfen):8.2f} MB")

    if verworfen:
        print("\nGroesste weggelassene Dateien:")
        for relativ, groesse in sorted(verworfen, key=lambda eintrag: -eintrag[1])[:8]:
            print(f"  {mb(groesse):7.2f} MB  {relativ}")

    if not args.kein_zip:
        archiv = ziel.with_suffix(".zip")
        packe(behalten, ziel, archiv)
        print(f"\nArchiv: {archiv}  ({mb(archiv.stat().st_size):.2f} MB)")


if __name__ == "__main__":
    main()
