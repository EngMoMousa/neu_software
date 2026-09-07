"""Baut kartierung_report.html aus der Vorlage und den Bildern in bilder/.

Die Bilder werden als data-URI eingebettet, damit die HTML-Datei eine einzelne
Datei bleibt und sich ohne Bilderordner weitergeben oder als PDF drucken laesst.

Reihenfolge:
    1. make_doku_bilder.py   erzeugt bilder/ und die Kennzahlen
    2. build_report.py       erzeugt kartierung_report.html

Aufruf:
    python build_report.py
"""

import base64
from pathlib import Path

DOKU_DIR = Path(__file__).resolve().parent
TEMPLATE = DOKU_DIR / "kartierung_report.template.html"
TARGET = DOKU_DIR / "kartierung_report.html"

IMAGES = {
    "__IMG_ROI__": "bilder/roi_vergleich.png",
    "__IMG_ZOOM__": "bilder/zoom_messpunkt.png",
    "__IMG_OVERLAY__": "bilder/stufe_overlay.png",
    "__IMG_MAP__": "bilder/karte_gesamt.png",
}


def main():
    html = TEMPLATE.read_text(encoding="utf-8")

    for token, relative_path in IMAGES.items():
        source = DOKU_DIR / relative_path
        if not source.exists():
            raise SystemExit(
                f"Bild fehlt: {source}\nZuerst make_doku_bilder.py ausfuehren."
            )
        data = base64.b64encode(source.read_bytes()).decode("ascii")
        html = html.replace(token, f"data:image/png;base64,{data}")
        if token in html:
            raise SystemExit(f"Platzhalter {token} konnte nicht ersetzt werden.")

    TARGET.write_text(html, encoding="utf-8")
    print(f"geschrieben: {TARGET.name} ({TARGET.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
