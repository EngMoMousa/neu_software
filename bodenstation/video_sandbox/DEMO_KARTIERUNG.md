# Kartierung als Video ansehen

Stand: 13.11.2026. Zwei abspielbare H.264-MP4s zeigen den vorhandenen
Entwicklungsstand. Die Aufnahmen und eingefrorenen Kartenversuche werden
dadurch nicht verändert.

## 1. Echtes Feldvideo mit wachsender Karte

[Feld-Kartierung abspielen](demo_videos/kartierung_20261113/feld_kartierung.mp4)

Links läuft das echte Luftvideo, rechts wächst die Karte mit den 13 bereits
registrierten Schlüsselbildern. Schwarz markiert noch nicht kartierte Bereiche,
Cyan den zuletzt registrierten Bildbereich. Der gelbe Beispielursprung bleibt
an derselben Kartenstelle. Der Ursprung wurde für die Darstellung in der
ersten Aufnahme gewählt; er ist kein gemessener geografischer Referenzpunkt.

Die Kartenzustände werden aus den gespeicherten Transformationen mit dem
vorhandenen Stitching-Verfahren neu zusammengesetzt. Das Video spielt diesen
Offline-Ablauf nach. Seine Abspielgeschwindigkeit ist keine Messung der
Live-Verarbeitung. In diesem Feldclip werden keine Eimerpositionen behauptet.

Quelle: [Mixkit 823 – Top down aerial view of an agriculture field](https://mixkit.co/free-stock-video/top-down-aerial-view-of-an-agriculture-field-823/),
auf der Quellseite als Mixkit Stock Video Free License angeboten.
Videoquelle und Prüfsumme: [Quellenkatalog](testdata/video_mapping_sources.json).

## 2. Ursprung und später entdecktes blaues Ziel

[Objektkartierung abspielen](demo_videos/kartierung_20261113/objekte_und_ursprung.mp4)

Der deutlich gekennzeichnete synthetische Kontrollversuch zeigt sechs bekannte
Bodenansichten und die tatsächlich vom Feldkartenmodul berechneten Zustände:

- Frühes Ziel `T001` wird relativ zum gewählten `(0,0)` eingetragen.
- In Ansicht 4 wird das zweite Ziel `T002` sichtbar.
- Bei der Rückkehr zur ersten Ansicht liegt `T002` außerhalb des Kamerabilds,
  bleibt aber mit seiner relativen Pixelposition auf der Karte.

Dies sind blaue Marker auf einer erzeugten Bodenebene, keine echten Eimer
und kein durchgeführter Flug. Die Positionsliste ist ein Ergebnis des
vorhandenen Karten-/Zuordnungsmoduls, kein manuell gezeichnetes Zielbild.
Grundlage: [Live-Feldkarten-Kontrollversuch](FIELD_MAPPING.md).

## Dateien und Reproduktion

Die Videos und Vorschaubilder liegen lokal in
`bodenstation/video_sandbox/demo_videos/kartierung_20261113/`.
MP4-Dateien sind wie andere Videos vom Git-Push ausgeschlossen.
Der [Dekodierungs- und Quellnachweis](demo_videos/kartierung_20261113/video_nachweis.json)
hält Bildzahlen, Videoprüfsummen und die bekannte synthetische Geometrie fest.

Zum erneuten Erzeugen einen neuen Ausgabeordner verwenden:

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
.venv/bin/python render_mapping_videos.py --output-dir demo_videos/neue_vorschau
```

Benötigt werden die bestehende Sandbox-Umgebung mit PyAV und das lokal
vorhandene Feldvideo samt geprüftem Kartenbündel. Für die interaktive
Ergebnisansicht weiterhin `bash run_video_mapping.sh --show` verwenden.

Aktuelle Grenzen bleiben bestehen: lokale Pixelkoordinaten, keine geprüften
Meter-/GPS-Positionen, keine bestätigte Feldgrenze und noch kein realer
Eimer-Kartierungsnachweis im Flug.
