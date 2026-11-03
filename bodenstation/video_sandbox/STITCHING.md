# Erster Stitching-Prototyp fuer eine Umgebungskarte

Ergaenzung vom 03.11.2026: [Automatische Videokartierung](VIDEO_MAPPING.md)
waehlt Schluesselbilder aus weiteren Probevideos aus und dokumentiert
Redundanz, Unschaerfe und abgewiesene Zuordnungen. Start:
`bash run_video_mapping.sh --show`. Die unten beschriebenen ersten
Ergebnisdateien bleiben als Nachweis des damaligen Stands erhalten.
Die [Objektkarte](OBJECT_MAP.md) ergaenzt inzwischen anwaehlbare Farbziel-IDs.

Stand: 29.10.2026. Aus **sieben echten Luftaufnahmen** eines Parkplatzes ist
eine gemeinsame Pixelkarte erzeugt. Das ist die erste Ausbaustufe fuer das
Teilziel „Zusammenfuehren von Luftaufnahmen zu einer Umgebungskarte“.
Zum Zeitpunkt dieses ersten Laufs waren Objekterkennung auf dieser Karte,
GPS-Zuordnung und Anflug weitere, noch offene Schritte.

## Start auf dem Mac

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
bash run_stitching.sh --show
```

Das benoetigt keinen Jetson und keinen Signaling-Server. Falls das Testvideo
fehlt, wird es mit Pruefsummenkontrolle geladen. Eine bestehende Karte wird
nur bei passenden Quellen-, Code- und Parameterpruefsummen weiterverwendet.
Geaenderte oder unvollstaendige Ergebnisse werden nicht still ueberschrieben.
Fuer einen neuen Lauf einen neuen `--output-dir` waehlen.

Im Fenster lassen sich ueber die Auswahlleiste **Gemeinsame Karte**,
**Aufnahmeflaechen**, **Ueberdeckung**, sieben **Einzelbilder** und sechs
**Merkmalszuordnungen** oeffnen. Mausrad zoomt, Ziehen verschiebt das Bild,
**Einpassen** stellt die Gesamtansicht wieder her.

Eigenes Video mit bewusst ausgewaehlten, ueberlappenden Quellframes:

```bash
bash run_stitching.sh --video /Pfad/zum/video.mp4 --frames 0,60,120,180 --output-dir /Pfad/zum/neuen_lauf --show
```

Fuer diese erste Variante sollten die Aufnahmen dieselbe weitgehend ebene,
strukturierte Bodenflaeche zeigen. Schwache Ueberlappung, bewegtes Wasser,
dominante bewegte Objekte und grosse Hoehenunterschiede sind problematisch.
Es wird kein allgemeiner 3D-Kartenaufbau behauptet.

## Datenquelle und feste Auswahl

Mixkit 49817, [Sunny parking lot in an aerial view from above](https://mixkit.co/free-stock-video/sunny-parking-lot-in-an-aerial-view-from-above-49817/).
Die Quellseite weist den Clip unter der **Mixkit Stock Video Free License**
aus. Quelle, Downloadadresse, Abrufdatum, SHA-256 und Frameauswahl stehen in
[stitching_sources.json](testdata/stitching_sources.json). Der Videodownload
bleibt wie andere Testvideos ausserhalb von Git.

Der Clip hat 363 Frames, 1280 × 720 Pixel und rund 23,976 Bilder/s.
Verwendet werden die Quellframes **0, 60, 120, 180, 240, 300, 360**.
Sie werden proportional auf 960 × 540 Pixel verkleinert. Die Auswahl ist
Entwicklungsmaterial fuer diesen Prototyp; sie ist kein unabhaengiger
Transfer- oder Genauigkeitstest. Vorhandene Bootsvideos und deren eingefrorene
Auswertungen werden nicht veraendert.

## Verfahren

Der Prototyp verwendet OpenCV-SIFT fuer lokale Bildmerkmale. Beidseitiges
Matching mit Distanzverhaeltnis 0,75 reduziert mehrdeutige Zuordnungen.
Vor der Schaetzung wird ein fest gesaeter Anteil von etwa 20 Prozent der
Paare zur Kontrolle zurueckgehalten. RANSAC bestimmt aus den uebrigen Paaren
eine Homographie vom aktuellen zum vorigen Bild.

Mindestens 24 Zuordnungen, 16 Inlier und 45 Prozent Inlier-Anteil sind
erforderlich. Die Merkmale muessen ausreichend ueber beide Bilder verteilt
sein. Zusaetzlich werden Ueberlappung, unplausible Skalierung, Umklappen,
projektive Horizonte und die maximal erlaubte Kartenflaeche geprueft.
Die geprueften Transformationen werden verkettet, Bilder in eine gemeinsame
Flaeche projiziert und anhand ihres Randabstands gewichtet ueberblendet.
Schwarze Bildpixel bleiben gueltige Daten; eine separate Maske kennzeichnet
Bereiche ohne Aufnahme.

Grundlagen: [OpenCV Merkmalszuordnung und Homographie](https://docs.opencv.org/4.x/d1/de0/tutorial_py_feature_homography.html),
[Homographie und ihre geometrischen Voraussetzungen](https://docs.opencv.org/4.x/d9/dab/tutorial_homography.html).
Implementierung: [stitching.py](stitching.py).

## Ergebnis des Parkplatzlaufs

| Pruefung | Ergebnis |
|---|---:|
| Zusammengefuegte Bilder | 7 |
| Kartengroesse | 1332 × 563 Pixel |
| Gueltige Bildflaeche relativ zur ersten Aufnahme | 1,413-fach, etwa 41 Prozent mehr |
| RANSAC-Inlier je benachbartem Bildpaar | 197 bis 292 |
| Medianfehler zurueckgehaltener automatischer Paare | 0,40 bis 0,59 Pixel |
| Kettenregistrierung gegen direkte Erst-/Letztbildregistrierung | 1,65 Pixel Median; 2,39 Pixel 95. Perzentil |
| Im Qt-Prueflauf geoeffnete Ansichten | 16 |

Die Fehler der Merkmalszuordnung sind **interne Bildpruefungen**, keine
vermessene Boden- oder GPS-Genauigkeit. Auch die zusaetzliche direkte
Erst-/Letztbildregistrierung verwendet dieselben Aufnahmen und dasselbe
Merkmalsverfahren. Sie zeigt Kettenkonsistenz, keine unabhaengige Wahrheit.

Die visuelle Pruefung zeigt zusammenpassende Bodenmarkierungen. An erhoehten
Lampen sind deutliche Doppelkonturen durch Parallaxe sichtbar; auch bewegte
Objekte koennen Geisterbilder hinterlassen. Die ueberblendete Karte ist
**kein orthorektifiziertes Orthofoto**. Fuer eine weitergehende Karte muessen
Hoehenunterschiede, bewegte Objekte, Kameraverzeichnung und Drift gesondert
behandelt werden.

Belege: [Karte](test_results/stitching_parking/mosaic.png),
[Aufnahmeflaechen](test_results/stitching_parking/footprints.png),
[Ueberdeckung](test_results/stitching_parking/coverage_preview.png),
[Zusammenfassung](test_results/stitching_parking/summary.json),
[GUI](test_results/stitching_parking/viewer_gui.png),
[GUI-Pruefung](test_results/stitching_parking/gui_check.json),
[Dateipruefsummen](test_results/stitching_parking/manifest.json).

## Koordinaten fuer den naechsten Schritt

[transforms.json](test_results/stitching_parking/transforms.json) speichert
fuer jeden ausgewaehlten Quellframe den Originalindex, Bildgroessen und die
Transformationen **Originalbild → Karte** sowie **Arbeitsbild → Karte**.
Die Ruecktransformation Karte → Arbeitsbild ist ebenfalls gespeichert.
Die Skalierung beruecksichtigt die Pixelmitten der Bildverkleinerung.

Der Kartenursprung liegt links oben; x zeigt nach rechts, y nach unten.
Die Orientierung kommt vom ersten Bild. Es gibt keinen Norden-, Meter-
oder GPS-Bezug. Ein spaeterer Objektmesspunkt muss aus genau dem zugehoerigen
Quellframe und dem richtigen Bildkoordinatensystem kommen. Koordinaten aus
der bisherigen 640-x-480-Liveansicht duerfen nicht ungeprueft in diese
960-x-540-Arbeitsbildtransformation eingesetzt werden.

## Tests und Reproduktion

```bash
cd bodenstation/video_sandbox
.venv/bin/python -m unittest test_stitching -v
bash run_stitching.sh --gui-check
```

Zwoelf neue Tests pruefen bekannte perspektivische Ansichten einer
synthetischen Ebene, Wiederholbarkeit, fehlende/inkonsistente Merkmale,
zu kleinraeumige Zuordnungen, zu wenig Ueberlappung, entartete Transformationen,
begrenzte Kartenflaechen, schwarze gueltige Pixel, Frameauswahl, Skalierung
und veraenderte Ergebnisdateien. Zusaetzlicher synthetischer Geometrienachweis:
[Kontrollpunkte und Fehler](test_results/stitching_validation/summary.json).
Die synthetischen Fehler belegen keine reale Messgenauigkeit.
Die gesamte Sandbox-Suite besteht mit 126 Tests. Der native WebRTC-/Qt-
Integrationstest wird dabei in einem eigenen Prozess wie beim regulaeren
Programmstart ausgefuehrt; er teilt keinen GUI-Lebenszyklus mit vorangehenden
Qt-Testfenstern. Eine erneute Berechnung in einem leeren temporaeren
Ergebnisordner liefert 20 bytegleiche Kernergebnisdateien im selben lokalen
Interpreter/OpenCV: [Replay-Pruefung](test_results/stitching_validation/replay.json).
Das ist keine Pruefung in einer neu installierten Betriebssystemumgebung.

Eine Gegenprobe mit den Frames 0, 276, 552 und 828 aus dem vorhandenen
Wasser-/Bootsvideo 1911 wird wegen nur vier beidseitig bestaetigter
Merkmalspaare im ersten Paar abgewiesen. Es entsteht keine Karte.
[Ablehnungsprotokoll](test_results/stitching_water_rejected/rejected.json).
Dies belegt diesen Gegenversuch, keine allgemeine Erkennung ungeeigneter Szenen.

## Naechster fachlicher Schritt

Mehrere reale Testobjekte, beispielsweise blaue Eimer, auf geeigneten
Aufnahmen erkennen und ihre Messpunkte mit den gespeicherten
Transformationen in die gemeinsame Karte uebertragen. Anschliessend muss
dieselbe physische Objektinstanz ueber mehrere Aufnahmen zusammengefuehrt
werden. Erst danach folgen geografische Referenzierung und die gesonderte
Flugsteuerungsanbindung fuer die Kartenauswahl.
