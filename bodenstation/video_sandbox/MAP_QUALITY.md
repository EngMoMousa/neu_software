# Kartenqualitaet an separaten Bildreferenzen

Stand: 03.11.2026. Der neue Pruefschritt vergleicht dieselben sichtbaren
Bildstellen aus verschiedenen Quellframes nach der Projektion auf die Karte.
Bodenmarkierungen und erhoehte Lampen werden getrennt ausgewertet. Die
gespeicherten Transformationen werden dabei **nicht neu angepasst**.

## Start

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
bash run_map_quality.sh --show
```

Der Standardlauf verwendet die gespeicherten Arbeitsbilder der automatischen
Parkplatzkarte. Kein Video-Download, Jetson oder eigener Drohnenflug ist
erforderlich. Die Eingabekarte und die Referenzen werden ueber Pruefsummen
und Bildgroessen geprueft. Ein bestehender Ergebnislauf wird nur bei passenden
Eingaben und Codepruefsummen geoeffnet, andernfalls einen neuen
`--output-dir` verwenden.

Eine Tabellenzeile waehlt eine Bildstelle. Drei Ansichten stehen bereit:

- **Abweichungen auf Karte:** gruene Bodenpunkte und orange erhoehte Punkte
  mit den projizierten Einzelpositionen und ihrer maximalen Paardifferenz.
- **Zwei Rohbilder vergleichen:** Quellframes separat waehlen und die
  Markierungen im Original-Arbeitsbild kontrollieren. Gelbes Kreuz und
  kleines Quadrat zeigen Messpunkt und angesetzte Markierungstoleranz.
- **Alle Referenzausschnitte:** Rohbildkacheln mit Quellframe und Koordinaten.

Mausrad vergroessert, Ziehen verschiebt, **Ansichten einpassen** setzt die
Ansichten zurueck. Diese Pruefansicht ist schreibgeschuetzt; sie aendert
weder die Karte noch die Referenzmarkierungen.

## Referenzen und ihre Herkunft

[parking_49817_v1.json](testdata/map_references/parking_49817_v1.json)
enthaelt sieben Bildstellen mit insgesamt 20 Beobachtungen in den
Quellframes 0, 252 und 362:

- Fuenf Kreuzungen von Parkplatzmarkierungen, als Bodenpunkte eingeordnet.
- Zwei ungefaehre sichtbare Mittelpunkte weisser Lampenkoepfe, als erhoeht
  eingeordnet.

Die Stellen wurden visuell in den unverzerrten Arbeitsbildern ausgewaehlt.
Koordinatenachsen und lokale Grauwertprofile der gemalten Linien dienten
zum Ablesen der Kreuzungen. Sie stammen nicht aus Homographien oder den
automatischen SIFT-Matchpaaren. Ein erster grober Markierungsentwurf lag
teilweise neben den Linien; er wurde nach der Rohbildkontrolle korrigiert.
Die Entwurfsabweichungen waren dabei bereits sichtbar. Deshalb sind dies
**gepruefte Entwicklungsreferenzen, kein blinder Holdout-Test**.

Die Markierungen sind nicht vermessen und nicht von mehreren Annotatoren
unabhaengig wiederholt. Die angenommene Toleranz von ±2 Arbeitsbildpixeln
pro Achse ist von der Entwicklung angesetzt, kein empirisch bestimmtes
Konfidenzintervall. Jede Beobachtung ist an Quellframe, Arbeitsbildgroesse
und SHA-256 der tatsaechlichen BGR-Pixel gebunden; eine andere Verkleinerung
oder ein Beschnitt darf nicht dieselben Koordinaten ungeprueft verwenden.

## Ausgefuehrter Befund

| Gruppe | Bildstellen | Paarvergleiche | Median der Differenzen | Groesste Differenz |
|---|---:|---:|---:|---:|
| Bodenmarkierungen | 5 | 13 | 1,10 Kartenpixel | 2,85 Kartenpixel |
| Erhoehte Lampenkoepfe | 2 | 6 | 25,09 Kartenpixel | 39,48 Kartenpixel |

Alle 13 Bodenvergleiche liegen innerhalb des angesetzten paarweisen
Markierungsbudgets; alle sechs Lampenvergleiche liegen darueber. Das Budget
wird aus den vier Ecken des Toleranzquadrats jeder Beobachtung in die Karte
uebertragen und fuer ein Paar addiert. Es ist ein deklarierter Vergleichsrahmen,
kein statistischer Genauigkeitsnachweis.

Der Unterschied zwischen Boden und Lampen spricht fuer Hoehenparallaxe als
wesentlichen Beitrag zu den sichtbaren Lampen-Doppelkonturen. Eine einzige
Ebenenhomographie kann verschiedene Szenentiefen nicht allgemein gleichzeitig
ausrichten. Aus diesem kleinen Versuch wird aber weder die Lampenhoehe
berechnet noch jeder Anteil eindeutig Parallaxe, Registrierung oder
Markierungsfehler zugeordnet.

Die Ergebnisse sagen **nicht**, dass die gesamte Karte 2,85 Pixel genau
ist. Fuenf Entwicklungsstellen decken weder das gesamte Bild noch andere
Videos ab. Paarvergleiche mit gemeinsamen Beobachtungen sind abhaengig.
Die Erst-/Letztbilddifferenz ist eine laengere Bildbaseline, kein isoliertes
Mass reiner Kameradrift. Gemeinsame Verzerrungen koennen trotz kleiner
gegenseitiger Differenzen bestehen bleiben. Meter- und GPS-Fehler lassen
sich daraus nicht ableiten.

## Dateien und Reproduktion

Ergebnisse unter `test_results/map_quality_parking_v1/`:

- [quality.json](test_results/map_quality_parking_v1/quality.json):
  Einzelpositionen, Paarvektoren, Gruppenstatistik und Grenzen.
- [pairs.csv](test_results/map_quality_parking_v1/pairs.csv) und
  [observations.csv](test_results/map_quality_parking_v1/observations.csv):
  auswertbare Einzelvergleiche und Arbeitsbild-/Kartenkoordinaten.
- [Referenzkacheln](test_results/map_quality_parking_v1/reference_sources.png),
  [Kartenabweichungen](test_results/map_quality_parking_v1/reference_disagreement.png),
  [GUI](test_results/map_quality_parking_v1/viewer_gui.png) und
  [Rohbildvergleich](test_results/map_quality_parking_v1/viewer_raw_comparison.png).
- `references.json`, `summary.json` und `manifest.json`: verwendete
  Referenzfassung, Eingabe-/Codeherkunft und Dateipruefsummen.

Automatische Pruefungen:

```bash
.venv/bin/python -X faulthandler run_tests.py
bash run_map_quality.sh --gui-check
```

Neun neue Tests pruefen bekannte Geometrie, eingespritzte Positionsfehler,
getrennte Gruppen, transformierte Markierungsbudgets, fehlende/andere
Quellbilder, falsche Punkte und doppelte Beobachtungen. Weitere Pruefungen
sichern unveraenderte Transformationen, reproduzierbare Exporte und die
Bindung der realen Entwicklungsmarkierungen an die gespeicherten Bilder.
Die separate Qt-Pruefung klickt jede Tabellenzeile und oeffnet alle
Referenzbeobachtungen in beiden Rohbildansichten.
Gesamtlauf und Wiederholungsbeleg:
[Validierung](test_results/map_quality_validation/summary.json).

Eigene Referenzdateien koennen nach demselben JSON-Schema mit
`--map-dir`, `--references` und einem neuen `--output-dir` ausgewertet werden.
Mindestens zwei Beobachtungen pro Bildstelle und exakte Pixelpruefsummen
sind erforderlich. Die Punkte muessen aus Rohbildern stammen; aus einer
geschaetzten Transformation zurueckgerechnete Sollpunkte waeren als
Referenzvergleich zirkulaer.

## Naechste Optimierung

Mit diesem Ausgangswert lassen sich Kompositionsvarianten vergleichen:
Nahtwahl beziehungsweise bevorzugte Einzelansichten koennen sichtbare
Doppelkonturen reduzieren, dabei aber Naehte oder angeschnittene Objekte
erzeugen. Eine solche Darstellungsverbesserung korrigiert nicht automatisch
die Geometrie. Registrierungs- und Darstellungsmetriken bleiben getrennt.

Anschliessend dieselben Verfahren an zusaetzlichen, vorab markierten
Bildstellen und weiteren Clips pruefen. Eine geometrische Korrektur darf
nicht an alle Pruefpunkte angepasst und danach an denselben Punkten als
unabhaengige Verbesserung bewertet werden. Reale Fluege bleiben fuer
diese Offline-Schritte zurueckgestellt.
