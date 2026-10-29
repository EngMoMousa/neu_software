# Realvideotest vom 20.10.2026

Dieser Bericht beschreibt den ersten Stand ohne zeitliche Zuordnung. Der
aktuelle Stand mit Tracker und verbessertem Farbprofil ist im
[Tracking-Test](TRACKING_TEST.md) dokumentiert. Die damaligen Ergebnisdateien
in den unten verlinkten Ordnern bleiben erhalten. `run_demo.sh` startet heute
standardmaessig den Tracker und schreibt neue Ergebnisse in `tracking/`.

Die Videos wurden aus dem Internet heruntergeladen und auf diesem Mac durch
die tatsaechliche klassische Sandbox-Pipeline verarbeitet. Die GUI wurde
zusaetzlich mit Qt im Offscreen-Modus bis zum Videoende ausgefuehrt.

## Eingaben und Wiederholung

Haupttest: [Mixkit 50185: Small boat sailing in the sea in an aerial shot](https://mixkit.co/free-stock-video/small-boat-sailing-in-the-sea-in-an-aerial-shot-50185/).
Gegenprobe: [Mixkit 1911: Boat in the open sea](https://mixkit.co/free-stock-video/boat-in-the-open-sea-1911/).
Beide Quellseiten weisen die [Mixkit Stock Video Free License](https://mixkit.co/license/#videoFree)
aus. Videodateien werden lokal geladen und bleiben ausserhalb von Git.
Quellseiten, Downloadadressen und SHA-256-Pruefsummen stehen in
[testdata/sources.json](testdata/sources.json).

Aus dem Sandboxordner:

```bash
bash run_demo.sh --baseline       # Haupttest ohne Zuordnung wiederholen
bash run_demo.sh --baseline --clip 1911 --profile profiles/mixkit_1911_white.json
bash run_demo.sh --gui-check      # aktueller Tracker: GUI bis Videoende pruefen
bash run_demo.sh --gui            # interaktive Sandbox mit aktuellem Tracker
```

Wiederholte Baseline-Laeufe stehen jetzt im jeweiligen Unterordner `baseline/`.
Der erste Aufruf installiert die Sandbox-Abhaengigkeiten. Fehlende Testvideos
werden heruntergeladen und gegen die dokumentierte Pruefsumme geprueft. Bei einer
abweichenden Datei bricht das Skript ab. Die Profile stehen unter `profiles/`.
`--gui` startet die Wiedergabe automatisch, ohne dass weitere Eingaben erforderlich
sind. Die Tests arbeiten mit Originaldauer und Originalbildrate; das Bild wird
fuer die Verarbeitung proportional auf 640 x 360 Pixel eingepasst.

## Ergebnis des Haupttests

| Pruefung | Ergebnis |
|---|---|
| Eingabe | 1280 x 720, 23,976 fps, 10,01 Sekunden |
| Vollstaendig dekodiert | 240 von 240 Frames |
| Frames mit Kandidat | 240 von 240 (100 % Detektionsabdeckung) |
| Kandidaten je Frame | genau einer |
| Visuelle Stichprobe | 12 gleichmaessig verteilte Frames, Markierung jeweils am Boot |
| GUI-Durchlauf | regulaer beendet, 240 Messpunkte |
| Export | Mess-CSV, Frameprotokoll, Karte, Kontaktbogen und MP4 |

Die Parameter wurden an dieser Aufnahme eingestellt: ROI 30–65 % horizontal,
25–70 % vertikal, Helligkeit mindestens 110, Saettigung maximal 120,
Flaeche 15–3000 px². Das ist ein Entwicklungs- und Funktionstest auf derselben
Aufnahme, kein unabhaengiger Generalisierungsnachweis.

Die zwoelf Stichproben wurden visuell kontrolliert. Es gibt bislang keine
manuellen Referenzpositionen fuer alle Frames; eine numerische Positionsgenauigkeit
oder eine Erkennungsgenauigkeit von 100 % wird deshalb nicht behauptet.

Ergebnisse unter [test_results/mixkit_50185/](test_results/mixkit_50185/):

- [Annotiertes Video mit Karte](test_results/mixkit_50185/annotated.mp4)
- [Kontrollbilder](test_results/mixkit_50185/contact_sheet.jpg)
- [GUI nach Videoende](test_results/mixkit_50185/gui.png)
- [Messpunkte](test_results/mixkit_50185/measurements.csv)
- [Frameprotokoll, einschliesslich Frames ohne Treffer](test_results/mixkit_50185/frames.csv)
- [Kennzahlen und Parameter](test_results/mixkit_50185/summary.json)

## Gegenprobe und erkannte Grenze

Mixkit 1911 wurde vollstaendig mit 829 Frames (13,83 Sekunden, 59,94 fps)
verarbeitet. In 664 Frames wurde mindestens ein Kandidat gefunden, maximal
fuenf Kandidaten je Frame. Die Detektionsabdeckung liegt bei 80,10 %.

Der [Kontaktbogen](test_results/mixkit_1911/contact_sheet.jpg) zeigt deutlich:
Die Auswahl der groessten hellen Kontur greift oft auf Wellen oder Kielwasser
statt auf das gelbliche Boot. Das Boot verlaesst spaeter das Bild; danach
bleiben teilweise falsche Treffer an der Wasseroberflaeche. Die gezeichnete
Trajektorie ist in diesem Fall kein verlaesslicher Objektpfad.

Die zweite Aufnahme ist daher ein dokumentierter Fehlerfall. Daraus folgt als
naechster Arbeitsschritt eine zeitliche Objektzuordnung mit explizitem Verluststatus,
statt bei jedem Frame unabhaengig die groesste helle Kontur zu waehlen.

## Kartierung und technische Grenzen

Die Karte ist eine Darstellung der Bildbewegung in Pixeln. Die Kamera folgt
dem Segelboot teilweise; der kleine Pfad ist deshalb keine Aussage ueber die
wirklich gefahrene Strecke. Kameraeigenbewegung ist nicht kompensiert. Weder
Meter noch GPS oder reale Geschwindigkeit sind aus diesem Test kalibriert.

`measurements.csv` des Auswertungsskripts ergaenzt die Sandbox-Messwerte um
`frame_index` (ab 0) und `video_time_seconds`. `frames.csv` protokolliert jedes
dekodierte Frame, auch wenn keine Detektion vorliegt. Die GUI-Mess-CSV hat
bisher noch keine durchgereichten Quellframe-Zeitstempel.

Getestete Umgebung: Python 3.9.6, PySide6 6.10.3, NumPy 2.0.2,
OpenCV 4.12.0.88. Die zuvor installierte OpenCV-5-Wheel hatte hier keine
FFmpeg-Unterstuetzung und konnte den MP4-Export nicht erzeugen. Die Sandbox
verwendet deshalb jetzt die gepruefte OpenCV-Version 4.12.0.88.

Die reinen Verarbeitungslaufzeiten stehen in `summary.json`. Sie schliessen
Dekodierung, GUI, Kartendarstellung und Videokodierung aus und sind kein
Nachweis fuer Echtzeitfaehigkeit der gesamten Anwendung. Die Laeufe fanden
teilweise gleichzeitig auf diesem Entwicklungsrechner statt.
