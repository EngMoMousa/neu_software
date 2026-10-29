# Erster Transfercheck: bisher unbenutzte Aufnahme

Quelle: [Two people paddling near a paradise beach](https://mixkit.co/free-stock-video/two-people-paddling-near-a-paradise-beach-50259/). 559 Frames bei 23.97602 fps, Canvas 640 x 360.

Vier Varianten mit unveraenderten Profilen aus dem Wellenvideo; Zuordnungsradius 8 Pixel. Stichprobenframes und Verarbeitung wurden vor der Rohbildsichtung lokal protokolliert, die visuell gesetzten Referenzen vor dem ersten Detektorlauf mit SHA-256 gesperrt. Das ist eine lokale Prozessdokumentation, keine externe Versiegelung oder menschlich unabhaengige Pruefung.

| Variante | Treffer | Fehlposition | Fehlend | RMS px | Frames mit Rohkandidat | Frames mit Messung |
|---|---:|---:|---:|---:|---:|---:|
| detection_color | 12 | 0 | 0 | 4.30 | 559 / 559 | 559 / 559 |
| detection_hull | 12 | 0 | 0 | 5.38 | 559 / 559 | 559 / 559 |
| tracking_color | 11 | 0 | 1 | 4.22 | 559 / 559 | 550 / 559 |
| tracking_hull | 11 | 0 | 1 | 5.18 | 559 / 559 | 550 / 559 |

Farbfilter mit Tracking: 4.22 Pixel RMS; mit Rumpfschaetzung: 5.18 Pixel RMS. Die Rumpfschaetzung ist auf diesem Clip nicht genauer. Sie bleibt eine optionale Versuchsfunktion; aus der Verbesserung am Entwicklungsclip folgt kein allgemeiner Vorteil.

RMS umfasst alle sichtbaren Stichproben mit Messung, auch Fehlpositionen. Ohne Messung wird kein Positionsfehler erfunden. Alle zwoelf Referenzbilder zeigen das Ziel; Fehlalarme bei Abwesenheit sind mit diesem Clip nicht beurteilbar. Die ungefaehren Rumpfboxen stammen aus Codex-Rohbildsichtung (geschaetzte Unsicherheit 3 Pixel). Ein einzelner neuer Clip belegt keine allgemeine Genauigkeit. Die Kamera bewegt sich; alle Kartenwerte sind Bildpixel ohne Stabilisierung, keine reale Bodenbahn.

## Einzelbelege

- detection_color: [Einzelwerte](detection_color_comparisons.csv), [Kontrollbilder](images/detection_color/contact_sheet.jpg), [Lauf](runs/detection_color/summary.json). Tracking-Zustaende: `{'detection_only': 559}`.
- detection_hull: [Einzelwerte](detection_hull_comparisons.csv), [Kontrollbilder](images/detection_hull/contact_sheet.jpg), [Lauf](runs/detection_hull/summary.json). Tracking-Zustaende: `{'detection_only': 559}`.
- tracking_color: [Einzelwerte](tracking_color_comparisons.csv), [Kontrollbilder](images/tracking_color/contact_sheet.jpg), [Lauf](runs/tracking_color/summary.json). Tracking-Zustaende: `{'searching': 7, 'acquiring': 2, 'tracking': 550}`.
- tracking_hull: [Einzelwerte](tracking_hull_comparisons.csv), [Kontrollbilder](images/tracking_hull/contact_sheet.jpg), [Lauf](runs/tracking_hull/summary.json). Tracking-Zustaende: `{'searching': 7, 'acquiring': 2, 'tracking': 550}`.

Reproduktion: `python run_transfer_evaluation.py --refresh --gui-check`. Ohne `--refresh` werden vorhandene Laeufe und ihre Pruefsummen kontrolliert. Aenderungen an Verarbeitung, Profilen oder gesperrten Referenzen werden abgewiesen; eine spaetere Anpassung braucht einen neuen Entwicklungsversuch mit eigener Kennzeichnung.

[Eingefrorener Quellstand](frozen_source.zip) mit Dateipruefsummen und Replay-Anleitung: Das Archiv in einen eigenen Ordner entpacken, die Abhaengigkeiten installieren und dort den Transferlauf starten. Das Video wird anhand seiner dokumentierten Pruefsumme heruntergeladen. So bleibt dieser Versuch auch nach weiteren Codeaenderungen reproduzierbar.

GUI-Lauf: vollstaendige Quellframes, Messpunktzahl und Tracking-Zustaende stimmen mit dem Offline-Lauf ueberein. [Pruefdatei](gui/verification.json), [GUI-Protokoll](gui/gui_check.json), [Bildschirmabbild](gui/gui.png).
