# Referenzauswertung der Video-Sandbox

Zuordnungsradius: **8 Pixel** im 640 x 360 Canvas. Dies ist ein Beispielkriterium fuer den Softwarevergleich, kein vereinbartes Abnahmekriterium.

26 visuell gesetzte Entwicklungs-Stichproben aus 2 Videos; 2 als nicht beurteilbar markierte Stichproben werden ausgeschlossen. Die Markierungen stammen aus Rohbildern ohne Detektions-Overlay. Die Herkunft und angegebene Unsicherheit stehen in den jeweiligen Referenzdateien; es sind keine dichten oder vermessenen Ground-Truth-Daten.

| Variante | Treffer | Position verfehlt | Messung fehlt | Falsch bei Abwesenheit | Abwesenheit korrekt | Ausgeschlossen | Praezision | Recall | RMS [px] |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Segelboot: Detektion | 12 | 0 | 0 | 0 | 0 | 0 | 100.0 % | 100.0 % | 5.00 |
| Segelboot: Tracking | 11 | 0 | 1 | 0 | 0 | 0 | 100.0 % | 91.7 % | 5.03 |
| Wellen: alter Weissfilter | 2 | 5 | 2 | 2 | 1 | 2 | 22.2 % | 22.2 % | 93.75 |
| Wellen: Farbfilter ohne Tracking | 2 | 7 | 0 | 0 | 3 | 2 | 22.2 % | 22.2 % | 11.73 |
| Wellen: Farbfilter mit Tracking | 2 | 6 | 1 | 0 | 3 | 2 | 25.0 % | 22.2 % | 11.79 |
| Wellen: lokale Rumpfschaetzung | 8 | 1 | 0 | 0 | 3 | 2 | 88.9 % | 88.9 % | 5.81 |
| Wellen: Rumpfschaetzung mit Tracking | 7 | 1 | 1 | 0 | 3 | 2 | 87.5 % | 77.8 % | 5.79 |

Ein Treffer liegt nur vor, wenn das Ziel sichtbar ist und der Messpunkt im Zuordnungsradius zur unteren Mitte der manuell markierten sichtbaren Rumpfbox liegt. Eine vorhandene Messung ausserhalb dieses Radius zaehlt als falsche Lokalisierung und geht sowohl in FP als auch FN ein. Der RMS-Wert umfasst alle sichtbaren Stichproben mit Messung, einschliesslich der Fehlpositionen. Fehlende Messungen haben keinen erfundenen Positionsfehler. Initiale Bestaetigungsframes werden als fehlende Messungen mitgezaehlt, wenn sie referenziert sind.

Die Farbkontur kann nur einen Teil des Rumpfs erfassen. Ein richtiger Objektkandidat ist daher noch kein Nachweis fuer einen korrekten Rumpf- oder Bodenkontaktpunkt. Die getrennten Varianten machen den Einfluss des Farbfilters und die Erfassungsverzoegerung des Trackers sichtbar.

Die lokale Rumpfschaetzung ist ein auf diesen Entwicklungsbildern erprobtes Zusatzverfahren. Sie erweitert den Farbkandidaten anhand des lokalen Lab-Hintergrundmodells. Am Suchrand auslaufende Komponenten werden auf der betreffenden Seite auf die Farbbox begrenzt. Das kann Kielwasser begrenzen, aber auch echte Rumpfteile abschneiden. Violett zeigt die geschaetzte Messbox; CSV-Dateien erhalten Farb-Messpunkt, Messbox und refinement_status. Die Zuordnung im Tracker verwendet weiterhin ausschliesslich die urspruengliche Farbkontur. Eine vollstaendige Silhouette oder ein physikalischer Bodenkontakt ist damit nicht nachgewiesen.

## Pruefbare Einzelvergleiche

- Segelboot: Detektion: [Einzelwerte](sailboat_detection_comparisons.csv), [Kontrollbilder](images/sailboat_detection/contact_sheet.jpg), [Laufmetadaten](runs/sailboat_detection/summary.json).
- Segelboot: Tracking: [Einzelwerte](sailboat_tracking_comparisons.csv), [Kontrollbilder](images/sailboat_tracking/contact_sheet.jpg), [Laufmetadaten](runs/sailboat_tracking/summary.json).
- Wellen: alter Weissfilter: [Einzelwerte](waves_white_detection_comparisons.csv), [Kontrollbilder](images/waves_white_detection/contact_sheet.jpg), [Laufmetadaten](runs/waves_white_detection/summary.json).
- Wellen: Farbfilter ohne Tracking: [Einzelwerte](waves_color_detection_comparisons.csv), [Kontrollbilder](images/waves_color_detection/contact_sheet.jpg), [Laufmetadaten](runs/waves_color_detection/summary.json).
- Wellen: Farbfilter mit Tracking: [Einzelwerte](waves_color_tracking_comparisons.csv), [Kontrollbilder](images/waves_color_tracking/contact_sheet.jpg), [Laufmetadaten](runs/waves_color_tracking/summary.json).
- Wellen: lokale Rumpfschaetzung: [Einzelwerte](waves_hull_detection_comparisons.csv), [Kontrollbilder](images/waves_hull_detection/contact_sheet.jpg), [Laufmetadaten](runs/waves_hull_detection/summary.json).
- Wellen: Rumpfschaetzung mit Tracking: [Einzelwerte](waves_hull_tracking_comparisons.csv), [Kontrollbilder](images/waves_hull_tracking/contact_sheet.jpg), [Laufmetadaten](runs/waves_hull_tracking/summary.json).

## Kalibrierung

Aktueller synthetischer Lauf: 120 Frames, 118 transformierte Messungen, RMS 0.01953 synthetische Meter. Die bekannten simulierten Referenzen belegen den Rechenweg; daraus folgt keine reale Messgenauigkeit. Die Internetvideo-Vergleiche bleiben in Pixeln.

## Reproduktion und Grenzen

`bash run_evaluation.sh --refresh` berechnet alle Varianten neu; ohne `--refresh` werden nur aktuelle, quell-, profil- und codegebundene Laeufe akzeptiert. Pruefsummen der Referenzen, Profile und Implementierung stehen in `summary.json`. Die nachgeschaltete Auswertung verwendet die eingefrorenen Referenzdateien; sie passt keine Parameter an.

Alle Videos wurden bereits zur Entwicklung verwendet. Die Stichprobenmetrik darf nicht als allgemeine Erkennungsgenauigkeit ausgegeben werden. Fuer einen Abgabenachweis fehlen weiterhin zusaetzliche unabhaengige Videos, eine menschliche Gegenpruefung der Rumpfreferenzen und vermessene reale Bodenreferenzen. Die Laufzeiten messen nur Verarbeitung/Zuordnung/Protokollierung und enthalten weder Video-I/O noch die vollstaendige GUI.
