# Arbeitsplan: Kartierung von Objekten in einer Umgebung

Stand: 29.10.2026. Massgeblich ist die vom Benutzer genannte Aufgabenstellung:

1. Luftaufnahmen zu einer Umgebungskarte zusammenfuehren (Stitching).
2. Unterschiedliche Objekte auf der Umgebungskarte erkennen.
3. Objektpositionen auf der Karte beziehungsweise anhand von GPS bestimmen.
4. Nach Anwahl auf der Karte eine Objektposition auf festgelegter Hoehe anfliegen.

Der blaue Eimer aus dem Vorgaengerprojekt ist ein moegliches Testobjekt.
Ein einzelner im Kamerabild verfolgter Eimer erfuellt die Gesamtaufgabe noch
nicht. Die bisherige Pixelspur im Kamerabild und eine gemeinsame
Umgebungskarte sind verschiedene Ergebnisse.

## Aktueller Stand

| Teil | Stand |
|---|---|
| Bildempfang und Analyse | Mac-Kamera direkt vom Benutzer als fluessig bestaetigt. Jetson-Empfang ohne Browser lokal mit echtem H.264/WebRTC geprueft; echter Jetson-/Tailscale-Test noch offen. |
| Stitching | Erster Offline-Prototyp: sieben echte Luftaufnahmen zu einer 1332 × 563 Pixel grossen Karte zusammengefuegt. Interne Registrierung, bekannte synthetische Geometrie, Gegenprobe und Qt-Ansichten geprueft. Noch kein Orthofoto oder GPS-Bezug. |
| Objekterkennung | Klassische Farb-/Helligkeitssegmentierung und einzelnes Zieltracking in Kamerabildern vorhanden. Unterschiedliche Objektarten, blaues Eimerprofil und gemeinsame Objektliste auf der Umgebungskarte noch offen. |
| Positionsbestimmung | Pixelmesspunkte und Transformationsmatrizen ausgewaehlter Aufnahmen zur gemeinsamen Karte vorhanden. Reale Boden-/GPS-Genauigkeit noch nicht nachgewiesen. |
| Anflug nach Kartenauswahl | Noch nicht implementiert. Zielplattform, Hoehenbezug und Schnittstelle zur Flugsteuerung sind festzulegen. |

## 1. Kleine, nachvollziehbare Umgebungskarte — erster Prototyp ausgefuehrt

- [x] Geeignetes Material mit ueberlappenden festen Bodenmerkmalen auswaehlen.
- [x] Quelle, Nutzungsangabe, Videopruefsumme und feste Frameauswahl dokumentieren.
- [x] Merkmalszuordnung, RANSAC-Homographie und gemeinsame Kartenflaeche implementieren.
- [x] Unzureichende Zuordnungen und unplausible Transformationen abweisen.
- [x] Einzelbilder, Merkmalszuordnungen, Ueberdeckung und Quellframe-zu-Karte-Matrizen speichern.
- [x] Synthetische Geometrie, ungeeignete Eingabe und Qt-Ergebnisansicht pruefen.
- [ ] Weitere reale Bodenaufnahmen und unabhaengige Kontrollpunkte pruefen.
- [ ] Kameraverzeichnung, Parallaxe, bewegte Objekte und Drift weiter behandeln.

Erster Lauf: sieben Parkplatzaufnahmen, gueltige Bildflaeche rund 1,413-mal
so gross wie die erste Aufnahme. Erhoehte Lampen zeigen Doppelkonturen.
Interne Merkmalsfehler sind keine vermessene Boden- oder GPS-Genauigkeit.
Bedienung und Belege: [Stitching](bodenstation/video_sandbox/STITCHING.md).

## 2. Objekte in der gemeinsamen Karte — naechster Arbeitsschritt

- [ ] Zielarten beziehungsweise unterscheidbare Versuchsobjekte verbindlich festlegen.
- [ ] Klassische Erkennungsprofile anhand realer Zielaufnahmen einstellen.
- [ ] Zielabwesenheit und aehnlich gefaerbte Stoerobjekte als Gegenproben pruefen.
- [ ] Messpunkt fachlich definieren; die Boxunterkante ist bisher nur eine Annahme.
- [ ] Objektmesspunkte aus dem richtigen Quellbildkoordinatensystem in Kartenpixel uebertragen.
- [ ] Mehrfachsichtungen desselben Objekts zusammenfuehren und eine Objektliste mit IDs aufbauen.
- [ ] Markierungen und anwaehlbare Objekte auf der gemeinsamen Karte darstellen.

Abnahme: Mehrere bekannte Testobjekte erscheinen mit nachvollziehbarer
Zuordnung auf der gemeinsamen Karte. Wiederholte Sichtungen erzeugen keine
unbemerkten Duplikate. Fehlalarme, fehlende Objekte und Positionsfehler werden
an getrennten Referenzen ausgewiesen.

## 3. Kartenpositionen und geografischer Bezug

- [ ] Herkunft, Achsen, Einheit und Unsicherheit jeder Position dokumentieren.
- [ ] Geeigneten Karten-/Bodenbezug mit bekannten Referenzen herstellen.
- [ ] Fuer GPS georeferenzierte Bezugspunkte oder eine geeignete Kombination aus
      Kamerakalibrierung, Kamerapose, Hoehe und Telemetrie verwenden.
- [ ] Abweichungen an unabhaengigen Kontrollpunkten pruefen.

Die GPS-Position der Drohne ist nicht automatisch die GPS-Position eines
sichtbaren Objekts. Die bereits vorhandene feste Ebenenkalibrierung ist
synthetisch geprueft; sie darf nicht ungeprueft auf eine bewegte Kamera
oder das gesamte Mosaik uebertragen werden.
Nachweis des bisherigen Teilverfahrens: [Kalibrierung](bodenstation/video_sandbox/KALIBRIERUNG.md).

## 4. Anflug eines ausgewaehlten Objekts

- [ ] Flugplattform und nutzbare Flugsteuerungsschnittstelle feststellen.
- [ ] Hoehenbezug und erlaubten Zielbereich definieren.
- [ ] Kartenauswahl in das Koordinatensystem der Flugsteuerung umsetzen.
- [ ] Zieluebergabe und Status zuerst in einer Simulation oder einem geeigneten
      Testbetrieb ohne realen Anflug pruefen.
- [ ] Anschliessend den realen Zielanflug getrennt abnehmen.

Abnahme: Die ausgewaehlte Objekt-ID, Kartenposition, uebergebene Flugposition
und festgelegte Hoehe sind nachvollziehbar. Erfolg wird am erreichten Ziel
geprueft, nicht allein am Absenden eines Befehls.

## Vorhandene Grundlagen und archivierte Nachweise

- [Direkter Jetson-Empfang](bodenstation/JETSON_DIREKT.md): lokaler H.264-/WebRTC-/Node-/Qt-Test,
  Verarbeitung bei ausgeblendetem Fenster, Senderneustart und Diagnose.
- [Mac-Kamera](bodenstation/MAC_KAMERA_TEST.md): Benutzer bestaetigt fluessige direkte Anzeige.
- [Klassische Liveanalyse](bodenstation/LIVE_ANALYSE.md): Filteransichten, Tracking,
  Pixelspur, Exporte und sichtbare Unterbrechungen bei Bildausfall.
- [Realvideotest](bodenstation/video_sandbox/REALVIDEO_TEST.md) und
  [Tracking-Test](bodenstation/video_sandbox/TRACKING_TEST.md): vorhandene Bootsaufnahmen.
- [Referenzauswertung](bodenstation/video_sandbox/AUSWERTUNG.md) und
  [eingefrorener Transfercheck](bodenstation/video_sandbox/TRANSFER_TEST.md):
  nachpruefbare bisherige Ergebnisse und deren Grenzen.

Die eingefrorenen Profile, Referenzen und Ergebnisdateien der bisherigen
Auswertungen bleiben erhalten. Sie belegen einzelne Verfahren, noch nicht
die gesamte Aufgabe aus Umgebungskarte, Objektposition und Anflug.

Abgabetermin und formale Hochschulvorgaben sind noch nicht hinterlegt.
Ein Zeitplan wird erst daran gebunden, wenn diese Informationen vorliegen.
