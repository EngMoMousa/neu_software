# Videokartierung ohne eigenen Drohnenflug

Stand: 03.11.2026. Die Offline-Entwicklung kann mit gespeicherten Luftvideos
weitergehen. Der neue Ablauf waehlt Schluesselbilder automatisch aus, fuegt
sie mit dem vorhandenen Stitching-Verfahren zusammen und speichert jede
Auswahl- und Ablehnungsentscheidung. Vier Ergebnisansichten und eine
abgewiesene Gegenprobe sind ausgefuehrt.

## Start auf dem Mac

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
bash run_video_mapping.sh --show
```

Das oeffnet die neue Feld-Demo. Kein Jetson, Browser, Signaling oder eigener
Drohnenflug ist erforderlich. Fehlende Quelldateien werden anhand des
Quellenkatalogs geladen und per SHA-256 geprueft. Vorhandene Ergebnisse werden
bei passenden Eingaben und Codepruefsummen geoeffnet, sonst wird ein neuer
`--output-dir` verlangt. Ein erster Rechenlauf kann je nach Rechner einige
Zeit dauern: Fuer die Auswahl werden zusaetzliche Pruefbilder registriert.
Die kleinere Anzahl der Kartenbilder belegt keinen schnelleren Gesamtlauf.

Im Fenster zwischen Karte, Aufnahmeflaechen, Ueberdeckung, Quellbildern,
Merkmalszuordnungen und **Automatische Bildauswahl** wechseln. In der
Kontaktansicht sind gewaehlte Frames gruen beschriftet. Mausrad zoomt,
Ziehen verschiebt, **Einpassen** zeigt das Gesamtbild.

Weitere gespeicherte Versuche:

```bash
# Bestehender Parkplatz mit neuer automatischer Auswahl
bash run_video_mapping.sh --source parking_49817 --show

# Schraegblick als problematischer Gegenversuch, 640 Pixel Arbeitsbreite
bash run_video_mapping.sh --source greenhouses_820 --max-width 640 \
  --output-dir test_results/video_mapping_greenhouses_820_full --show

# Vergleich: oberste 30 Prozent bewusst abschneiden
bash run_video_mapping.sh --source greenhouses_820 --max-width 640 \
  --crop-top-fraction .30 \
  --output-dir test_results/video_mapping_greenhouses_820_ground_crop --show

# Eigenes gespeichertes Video; Frameindizes werden automatisch bestimmt
bash run_video_mapping.sh --video /Pfad/zum/video.mp4 \
  --output-dir /Pfad/zum/neuen_kartenlauf --show
```

`--sample-seconds` bestimmt den nominalen Zeitabstand der Pruefbilder,
standardmaessig 0,5 s. `--max-width` bestimmt die Arbeitsaufloesung.
Bei mehr als 120 Pruefbildern wird vor der Auswahl abgebrochen; dann den
Zeitabstand erhoehen oder einen kuerzeren Clip verwenden. Maximal 20 Bilder
werden automatisch in die Karte aufgenommen. Ein erreichtes Limit wird
ausgewiesen; der restliche Videoteil gilt damit nicht als kartiert.

## Was verbessert wurde

Die alte feste Auswahl mit `run_stitching.sh --frames ...` bleibt erhalten.
Der neue Ablauf ergaenzt davor folgende Auswahl:

1. Eindeutige Quellframe-Indizes dekodieren und Bildgroesse/Bildausschnitt
   samt Originalbild-zu-Arbeitsbild-Matrix speichern.
2. Unschaerfe mit Laplace-Varianz am Arbeitsbild pruefen; Grenze 12 ist eine
   Entwicklungsheuristik, kein universeller Schaerfenachweis.
3. SIFT-Merkmale und eine abgesicherte Homographie zum letzten gewaehlten
   Bild bestimmen. Die bestehenden Match-, Inlier-, Verteilungs-, Geometrie-
   und zurueckgehaltenen Paarpruefungen bleiben wirksam.
4. Nur eine ausreichend neue Ansicht aufnehmen: mindestens 8 Prozent neue
   projizierte Bildflaeche oder 6 Prozent Eckpunktbewegung relativ zur
   Bilddiagonalen. Das brauchbare Endbild darf diese Grenzen auf ein Viertel
   reduzieren, damit ein kleiner letzter Zugewinn erhalten bleibt.
5. Redundante und abgewiesene Pruefbilder protokollieren. Eine gescheiterte
   Zuordnung veraendert den letzten gueltigen Anker nicht. Ein spaeterer
   erfolgreicher Anschluss beweist nicht den Inhalt der ausgelassenen Bilder.

Die neue Flaechenberechnung schneidet das projizierte Viereck in doppelter
Genauigkeit am Bildrechteck. Ein Regressionstest zeigte bei fast identischen
Kanten eine falsche Schnittflaeche von `intersectConvexConvex` nach Float32-
Rundung. Die neue Auswahl behandelt identische Bilder korrekt als redundant.
Der archivierte Stitching-Kern wird fuer diesen Fix nicht veraendert.

Beim Beschnitt enthaelt die Transformationsmatrix sowohl dessen Versatz als
auch die Skalierung mit Pixelmittenkonvention. Die gespeicherten Kartenbuendel
sind mit der vorhandenen [Objektkarten-Verarbeitung](OBJECT_MAP.md) kompatibel.
Diese Kompatibilitaet ist keine bestaetigte Erkennung bestimmter Objektarten.

## Ergebnisse der Entwicklungsversuche

| Versuch | Pruefbilder → Kartenbilder | Kartengroesse | Gueltige Flaeche relativ zum ersten Bild |
|---|---:|---:|---:|
| Rotierende Feld-Draufsicht 823, Breite 960 | 26 → 13 | 1809 × 1720 px | 2,944-fach |
| Parkplatz 49817, Breite 960 | 32 → 6 | 1335 × 564 px | 1,416-fach |
| Gewaechshaeuser 820, Vollbild, Breite 640 | 21 → 11 | 1274 × 406 px | 1,258-fach |
| Gewaechshaeuser 820, oben 30 % beschnitten, Breite 640 | 21 → 11 | 640 × 279 px | 1,071-fach |
| Wasser/Boot 1911, Breite 640, Abstand 1 s | 15 → 1; 14 Zuordnungen abgewiesen | **Keine Karte** | Nicht anwendbar |

Beim Parkplatz wurden zuvor sieben manuell festgelegte Bilder verwendet.
Die neue Auswahl nutzt sechs andere Zeitpunkte einschliesslich Frame 362
statt 360. Die internen Kettenabweichungen betragen jetzt 1,20 px Median
und 1,65 px beim 95. Perzentil. Unterschiedliche Frameauswahlen und das
fehlende vermessene Soll erlauben daraus keinen Nachweis besserer realer
Bodengenauigkeit. Lampen koennen weiterhin Doppelkonturen erzeugen.

Beim Feld betraegt die interne Kettenabweichung 0,86 px Median und 1,82 px
beim 95. Perzentil. Die visuelle Pruefung zeigt einen gemeinsamen Feld-
ausschnitt bei wechselnder Kameradrehung. Vegetation ist nicht eben;
damit ist die Karte kein vermessenes Orthofoto.

Der Gewaechshaus-Schraegblick zeigt trotz kleiner interner Paarfehler
**sichtbar stark verzerrte Horizonte und Berge**. Das ist eine problematische
Bildmontage, keine geeignete Bodenkarte. Der bewusste Beschnitt entfernt
diesen Bildteil, korrigiert aber weder Hoehenparallaxe noch Dachgeometrie.
Bei beiden Varianten scheitert die direkte Erst-/Letztbildkontrolle.
Sie bleiben als warnend beschriftete Gegenversuche erhalten.

## Belege und Reproduktion

- [Feldkarte und GUI](test_results/video_mapping_field_823/viewer_gui.png),
  [Auswahlentscheidungen](test_results/video_mapping_field_823/selection.json).
- [Parkplatzkarte und GUI](test_results/video_mapping_parking_49817/viewer_gui.png),
  [Auswahluebersicht](test_results/video_mapping_parking_49817/viewer_selection.png).
- [Schraegblick vollstaendig](test_results/video_mapping_greenhouses_820_full/viewer_gui.png)
  und [mit Beschnitt](test_results/video_mapping_greenhouses_820_ground_crop/viewer_gui.png).
- [Abgewiesenes Wasservideo](test_results/video_mapping_water_1911_rejected/rejected.json).
- [Validierung und Vergleichszahlen](test_results/video_mapping_validation/summary.json).

151 Sandboxtests bestanden mit `.venv/bin/python -X faulthandler run_tests.py`.
Elf neue Tests pruefen automatische Auswahl, statische Clips, Unschaerfe,
Szenenschnitt und Wiederanschluss, Endbilder, bekannte Bewegung/Flaeche,
Arbeitsgrenzen, echte Videodekodierung, Beschnittmatrizen und Integritaet.
Die GUI-Pruefung oeffnet 29 Feld-, 15 Parkplatz- und je 25 Gewaechshaus-
Ansichten. Eine neue Parkplatzberechnung liefert 20 bytegleiche zentrale
Exportdateien; der Nachweis gilt fuer dieselbe Softwareumgebung.

Jeder erfolgreiche Lauf enthaelt das bisherige Kartenbuendel mit Bildern,
Masken, Ueberdeckung und `transforms.json`; hinzu kommen `selection.json`
und `selection_contact_sheet.png`. `summary.json` enthaelt Warnungen und
interne Kettenkonsistenz. `manifest.json` sichert die gespeicherten Dateien.
Eine Ablehnung liefert Auswahlbericht und `rejected.json`, keine erfundene Karte.

Quellen und Downloads: [video_mapping_sources.json](testdata/video_mapping_sources.json).
Die neuen Clips [Feld-Draufsicht 823](https://mixkit.co/free-stock-video/top-down-aerial-view-of-an-agriculture-field-823/)
und [Gewaechshaeuser 820](https://mixkit.co/free-stock-video/agriculture-field-from-above-820/)
werden auf ihren Quellseiten unter der Mixkit Stock Video Free License
angeboten. Videos bleiben ausserhalb von Git; Quellen, Abrufdatum und
Pruefsummen sind gespeichert. Alle verwendeten Clips sind Entwicklungsmaterial,
kein bisher unbenutzter Genauigkeits- oder Transfernachweis.

## Weiterarbeit ohne Drohne

Der erste [separate Bildreferenzvergleich](MAP_QUALITY.md) ist inzwischen
ausgefuehrt: fuenf Bodenmarkierungen und zwei Lampenkoepfe in Rohbildern,
getrennte Abweichungen und nachvollziehbare Referenzherkunft.
Start: `bash run_map_quality.sh --show`. Diese geprueften Entwicklungsstellen
sind kein blinder Holdout- oder vermessener Bodenreferenztest.
Als Naechstes koennen Nahtwahl gegen Geisterbilder und spaeter geometrische
Korrekturen getrennt verglichen werden, mit weiteren vorab markierten Punkten.
Reale Farbziele lassen sich zusaetzlich mit einer ueber einem Tisch oder
Boden bewegten Kamera und bekannten Abstaenden aufnehmen. Ein Drohnenflug
ist fuer diese Software- und Objektversuche nicht erforderlich.

Der Flugteil bleibt zurueckgestellt. GPS-Bezug, reale Bodengenauigkeit und
Eimer-Erkennungsraten werden durch diese Videokarten nicht ersetzt.
