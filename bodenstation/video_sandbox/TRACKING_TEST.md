# Zeitliche Objektverfolgung und Farbfilter

Stand: 20.10.2026. Die klassische Sandbox verknuepft Detektionen jetzt zeitlich.
Die Kartierung speichert nur tatsaechlich beobachtete und zugeordnete Punkte.

Die spaeter ergaenzte [Referenzauswertung](AUSWERTUNG.md) unterscheidet jetzt
Objektverfolgung und Position des Messpunkts: Am gelblichen Rumpfteil bleiben
die Kandidaten stabil, die Referenz des ganzen sichtbaren Rumpfs wird aber
teilweise deutlich verfehlt. Die folgenden Framezahlen sind deshalb weiterhin
Funktionsnachweise, keine Positionsgenauigkeit.

Inzwischen ist eine optionale Kalibrierung fuer eine feste Kamera und eine
lokale Bodenebene hinzugekommen. Diese Internetvideo-Laeufe verwenden sie
mangels bekannter Bodenreferenzen weiterhin nicht. Aktueller Umfang und
synthetischer Nachweis: [Kalibrierung](KALIBRIERUNG.md).

## Verhalten

Die automatische Erfassung beginnt erst bei einem eindeutigen Kandidaten, der
mindestens drei Beobachtungen und 0,08 Sekunden lang konsistent bleibt.
Anschliessend werden Kandidaten nach ihrer Entfernung zur vorhergesagten Position
geordnet. Ein Sprung muss zusaetzlich zur letzten Beobachtung passen:

- Bewegungsgrenze: 120 Canvaspixel pro Videosekunde plus 6 Pixel Ortungstoleranz.
- Zulaessige Flaechenaenderung: Faktor 1/2,5 bis 2,5 zur letzten Beobachtung.
- Bei aehnlich plausiblen Kandidaten wird die Messung ausgesetzt.
- Ohne passende Beobachtung: `missing`, ohne geschaetzten CSV-Messpunkt.
- Nach mehr als 0,35 Videosekunden ohne passende Beobachtung: `lost`.
- `lost` bleibt bestehen, bis `Ziel neu erfassen`, ein Video-Neustart oder eine
  Parameteraenderung eine neue Erfassung ausloest.

Der Button `Ziel neu erfassen` startet die automatische Bestaetigung neu; er
waehlt kein bestimmtes Objekt mit der Maus aus. Die bisherige manuelle
Template-Verfolgung unter `Boot markieren` bleibt eine gesonderte Bildanzeige
und steuert die klassische Messpunktzuordnung nicht.

Neue bestaetigte Verfolgungen erhalten eine neue `track_id`. Ein kurzer
Messausfall kann dieselbe Kennung behalten; die Kartenlinie bleibt trotzdem
an der Luecke unterbrochen. Auch die Anzeigeglaettung ueberbrueckt diese Luecke
nicht. Ein alter Punkt wird bei `missing` oder `lost` nicht als aktuelle Position
mit rotem Punkt und Ursprungslinie dargestellt.

Die Zeitbasis stammt aus dem Quellvideo (`frame_index / fps`), nicht aus der
Rechenzeit. Frame-Skip behaelt die originalen Indizes; bei Video-Loops beginnt
die Zeit wieder bei null und die Zuordnung wird vorher zurueckgesetzt.

## Farbfenster gegen Kielwasser

Das neue Farbfenster nutzt OpenCV-HSV: Farbton 0–179, Saettigung 0–255.
`Farbton mindestens/maximal`, `Saettigung mindestens` und das maximale
Seitenverhaeltnis stehen im Einstelldialog. Ein um null umlaufendes Farbfenster
ist derzeit nicht vorgesehen; die untere Hue-Grenze muss kleiner/gleich der
oberen sein. Alte Version-1-Profile ohne die vier neuen Felder behalten den
bisherigen Weissfilter und das Seitenverhaeltnis 3,2.

Das schwierige Video 1911 benoetigt ein angepasstes Profil fuer den gelblichen
Rumpf: Farbton 5–50, Saettigung 20–255, Helligkeit mindestens 110,
Flaeche 8–3000 px², maximales Seitenverhaeltnis 8. Der urspruengliche
Weissfilter steht weiterhin in `profiles/mixkit_1911_white.json`.

Eine Zwischenauswertung nur mit neuer zeitlicher Zuordnung und altem Weissfilter
lieferte weiterhin eine falsche Erfassung an Reflexen. Erst die passende
Segmentierung liefert die Boot-Kandidaten. Die Verbesserung am zweiten Video
ist daher der Kombination aus Farbprofil und zeitlicher Zuordnung zuzuschreiben.

## Vollstaendige Tests auf realen Videos

| Video | Verarbeitete Frames | Bestaetigungsframes | Zugeordnete Messungen | Fehlende Messung | Verloren |
|---|---:|---:|---:|---:|---:|
| Segelboot 50185 | 240 | 2 | 238 | 0 | 0 |
| Gelbliches Boot 1911 | 829 | 5 | 665 | 20 | 139 |

Im Segelbootvideo liegt durchgehend ein Rohkandidat vor; die ersten zwei Frames
dienen der Bestaetigung. Die 238 Messungen liegen in Frame 2–239 mit Kennung 1.

Im zweiten Video wird derselbe Rumpf in Frame 5–669 mit Kennung 1 verfolgt.
Ab Frame 670 entstehen keine weiteren Messpunkte. Nahe dem rechten Bildrand
wird das Ziel zu klein bzw. verlaesst das Bild; nach 20 fehlenden Beobachtungen
wechselt der Status in Frame 690 auf `lost`. Die uebrigen 139 Frames erzeugen
keine falsche Fortsetzung am Kielwasser.

Die Kontrollboegen beider Laeufe wurden visuell geprueft. Im zweiten Bogen liegen
die Markierungen in den verfolgten Stichproben am Bootsrumpf; die letzten drei
Stichproben zeigen `missing` bzw. `lost` ohne aktive Zielmarkierung.
Es gibt noch keine durchgaengigen manuellen Referenzpositionen oder ein
unabhaengiges Testvideo fuer das abgestimmte Farbprofil. Die Zahlen sind
Funktionsnachweise und Messabdeckung, keine gemessene Erkennungsgenauigkeit.

Beide Qt-Durchlaeufe sind bis zum Videoende ausgefuehrt. Frameanzahl,
Statusverteilung und Anzahl der Messpunkte stimmen jeweils mit der
Offline-Auswertung ueberein. Beide Ausgabevideos wurden erneut vollstaendig
dekodiert: 240 bzw. 829 Frames mit 640 x 540 Pixeln.

## Ergebnisse und Reproduktion

Aus dem Sandboxordner:

```bash
bash run_demo.sh --gui --clip 1911
bash run_demo.sh --clip 1911
bash run_demo.sh --gui-check --clip 1911
```

Ohne `--clip` wird das Segelbootvideo verwendet. Neue Ergebnisse liegen unter
`test_results/mixkit_<ID>/tracking/`. Die frueheren Ergebnisse ohne zeitliche
Zuordnung bleiben im jeweiligen uebergeordneten Ordner erhalten.
`--baseline` erzeugt einen separaten Lauf ohne Zuordnung unter `baseline/`;
`--profile profiles/mixkit_1911_white.json` verwendet den alten Weissfilter.

- Boot mit Wellen: [Video](test_results/mixkit_1911/tracking/annotated.mp4),
  [Kontrollbilder](test_results/mixkit_1911/tracking/contact_sheet.jpg),
  [Karte](test_results/mixkit_1911/tracking/map.png),
  [GUI](test_results/mixkit_1911/tracking/gui.png),
  [Kennzahlen](test_results/mixkit_1911/tracking/summary.json).
- Segelboot: [Video](test_results/mixkit_50185/tracking/annotated.mp4),
  [Kontrollbilder](test_results/mixkit_50185/tracking/contact_sheet.jpg),
  [Kennzahlen](test_results/mixkit_50185/tracking/summary.json).

Die GUI exportiert jetzt `frame_index`, `video_time_seconds`, `track_id` und
`track_status` zusammen mit den Messpunkten. Die Zuordnungsgrenzen werden
ebenfalls in den Messdaten gespeichert. `Frameprotokoll speichern` exportiert
auch die verarbeiteten Frames ohne Messung, mit Status, Begruendung, Quelle und
Parametern. Bei deaktivierter klassischer Verarbeitung wird kein klassisches
Frameprotokoll geschrieben.

Die sichtbare Karte bleibt auf die letzten 600 Trajektorieneintraege begrenzt;
CSV und Frameprotokoll enthalten den gesamten Lauf. Alle Koordinaten bleiben
Pixel. Kameraeigenbewegung, Bodenmassstab und GPS sind nicht kalibriert.

## Automatische Pruefungen

19 Tests pruefen unter anderem Erfassung, Konkurrenzobjekte, Mehrdeutigkeit,
Groessenspruenge, kurze und lange Ausfaelle, neue Kennungen nach Neustart,
verschiedene Bildraten, Frame-Skip und Loops mit echtem Video-Worker,
unterbrochene Kartenlinien, Farbfilter und alte Parameterprofile.

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s . -p 'test_*.py' -v
```

Die Verfahren bleiben auf passende Farbe, Kontrast und Bewegung angewiesen.
Eine falsche, aber laenger stabile Ersterfassung oder ein aehnlich aussehendes
nahes Objekt kann durch geometrische Zuordnung allein nicht ausgeschlossen
werden. Beim gewaehlten Farbprofil fuer Video 1911 wurde dieser Fehler in den
kontrollierten Stichproben nicht beobachtet.
