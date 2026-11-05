# Arbeitsplan: Kartierung von Objekten in einer Umgebung

Stand: 05.11.2026. Massgeblich ist die vom Benutzer genannte Aufgabenstellung:

1. Luftaufnahmen zu einer Umgebungskarte zusammenfuehren (Stitching).
2. Unterschiedliche Objekte auf der Umgebungskarte erkennen.
3. Objektpositionen auf der Karte beziehungsweise anhand von GPS bestimmen.
4. Nach Anwahl auf der Karte eine Objektposition auf festgelegter Hoehe anfliegen.

Der blaue Eimer aus dem Vorgaengerprojekt ist ein moegliches Testobjekt.
Ein einzelner im Kamerabild verfolgter Eimer erfuellt die Gesamtaufgabe noch
nicht. Die bisherige Pixelspur im Kamerabild und eine gemeinsame
Umgebungskarte sind verschiedene Ergebnisse.

Am 05.11. wurde das Zielbild konkretisiert: einen sichtbaren Bodenpunkt
als `(0,0)` waehlen, waehrend der Kamerabewegung eine gemeinsame Karte
aufbauen und spaeter entdeckte Eimer/Gegenstaende relativ dazu dauerhaft
eintragen. Zusaetzlich sollen Feldgeometrie, Konturen und spaeter ein
geografischer Bezug hinzukommen. Der neue
[Live-Feldkartenmodus](bodenstation/video_sandbox/FIELD_MAPPING.md)
verbindet dafuer die bisherigen Bausteine als begrenzten Entwicklungsstand.

Ein eigener Drohnenflug ist derzeit laut Benutzer nicht moeglich.
Die Entwicklung erfolgt deshalb mit Probevideos und dem inzwischen
bestaetigten Live-Kameraaufbau. Strukturierte Tisch-/Bodenflaechen koennen
den neuen Live-Kartenmodus pruefen. Der reale Flugteil bleibt zurueckgestellt.

## Aktueller Stand

| Teil | Stand |
|---|---|
| Bildempfang und Analyse | Direkter Empfang vom echten Jetson ueber Tailscale am 05.11. bestaetigt: 1.407 dekodierte, 914 analysierte Bilder; anschliessend bewusster Senderstopp. ICE-Nachrichten und DTLS-Rollenwahl fuer GStreamer 1.14 angepasst. Dauerlauf und Zielgenauigkeit offen. |
| Stitching | Automatische Schluesselbildauswahl ergaenzt. Feld und Parkplatz zu Pixelkarten zusammengesetzt; Gewaechshaus-Schraegblick mit/ohne Beschnitt als problematischer Vergleich, Wasserclip abgewiesen. Noch kein Orthofoto oder GPS-Bezug. |
| Objekterkennung | Blaue und rote Farbkandidaten werden in Quellbildern erkannt, auf die gemeinsame Karte projiziert und zu IDs zusammengefuehrt. Fuenf bekannte synthetische Ziele geprueft; echte Eimerklassen und Realwelt-Fehlerraten noch offen. |
| Positionsbestimmung | Pixelmesspunkte und Transformationsmatrizen ausgewaehlter Aufnahmen zur gemeinsamen Karte vorhanden. Reale Boden-/GPS-Genauigkeit noch nicht nachgewiesen. |
| Live-Feldkarte | Hintergrundkartierung, waehlbarer fester Ursprung, mehrere Farbziel-IDs und relative Pixelpositionen implementiert. Spaetes Ziel und Rueckkehr im synthetischen Ablauf geprueft; echter Feld-/Eimertest offen. |
| Feldgeometrie | Konturen und Loecher der beobachteten Bildflaeche exportierbar. Echte Feldgrenze, Massstab und geografische Referenzen noch nicht bestimmt. |
| Anflug nach Kartenauswahl | Auswahl und Herkunftsanzeige auf der Pixelkarte vorhanden. Zieluebergabe und Anflug noch nicht implementiert; Plattform, Hoehenbezug und Schnittstelle sind festzulegen. |

## 1. Kleine, nachvollziehbare Umgebungskarte — erster Prototyp ausgefuehrt

- [x] Geeignetes Material mit ueberlappenden festen Bodenmerkmalen auswaehlen.
- [x] Quelle, Nutzungsangabe, Videopruefsumme und feste Frameauswahl dokumentieren.
- [x] Merkmalszuordnung, RANSAC-Homographie und gemeinsame Kartenflaeche implementieren.
- [x] Unzureichende Zuordnungen und unplausible Transformationen abweisen.
- [x] Einzelbilder, Merkmalszuordnungen, Ueberdeckung und Quellframe-zu-Karte-Matrizen speichern.
- [x] Synthetische Geometrie, ungeeignete Eingabe und Qt-Ergebnisansicht pruefen.
- [x] Automatische Auswahl mit Unschaerfe-, Redundanz- und Zuordnungspruefung ergaenzen; alle Entscheidungen speichern.
- [x] Zwei weitere echte Entwicklungsclips und bewussten Bildbeschnitt vergleichen; ungueltige Horizonte als Grenze dokumentieren.
- [x] Separate visuelle Entwicklungsreferenzen auf Rohbildern pruefen: fuenf Bodenstellen und zwei Lampen, Abweichungen getrennt auswerten.
- [x] Inkrementelle Live-Kartierung als Hintergrundprozess mit begrenzter Warteschlange integrieren.
- [ ] Weitere reale Bodenaufnahmen und unabhaengige Kontrollpunkte pruefen.
- [ ] Kameraverzeichnung, Parallaxe, bewegte Objekte und Drift weiter behandeln.

Erster Lauf: sieben Parkplatzaufnahmen, gueltige Bildflaeche rund 1,413-mal
so gross wie die erste Aufnahme. Erhoehte Lampen zeigen Doppelkonturen.
Interne Merkmalsfehler sind keine vermessene Boden- oder GPS-Genauigkeit.
Bedienung und Belege: [Stitching](bodenstation/video_sandbox/STITCHING.md).
Neuer Ablauf ohne eigene Fluege: [Videokartierung](bodenstation/video_sandbox/VIDEO_MAPPING.md),
Start `bash run_video_mapping.sh --show` im Sandboxordner.

Der erste [Bildreferenzvergleich](bodenstation/video_sandbox/MAP_QUALITY.md)
zeigt 1,10 px Median bei den Bodenmarkierungen und bis zu 39,48 px bei
Lampenkoepfen. Dies sind Bilddifferenzen an Entwicklungsstellen, keine
vermessenen Bodenfehler. Start: `bash run_map_quality.sh --show`.

Naechste Offline-Schritte: Nahtwahl gegen sichtbare Doppelkonturen
vergleichen und weitere Referenzen vorab markieren. Reine Bildkomposition
und geometrische Korrektur getrennt bewerten; keine Korrektur an allen
Pruefpunkten fitten und anschliessend dieselben Punkte als unabhaengigen
Nachweis verwenden. Fuer reale Farbziele ist alternativ
eine bewegte Kamera ueber einem bekannten Tisch-/Bodenaufbau geeignet.

## 2. Objekte in der gemeinsamen Karte — kontrollierter Prototyp ausgefuehrt

- [ ] Zielarten beziehungsweise unterscheidbare Versuchsobjekte verbindlich festlegen.
- [ ] Klassische Erkennungsprofile anhand realer Zielaufnahmen einstellen.
- [ ] Zielabwesenheit und aehnlich gefaerbte Stoerobjekte als Gegenproben pruefen.
- [ ] Messpunkt fuer reale Versuchsobjekte fachlich festlegen; der neue Farbkonturschwerpunkt ist noch kein verifizierter Bodenkontaktpunkt.
- [x] Objektmesspunkte aus dem richtigen Arbeitsbildkoordinatensystem in Kartenpixel uebertragen und synthetisch pruefen.
- [x] Mehrfachsichtungen konservativ zusammenfuehren, Mehrdeutigkeiten behalten und eine Objektliste mit IDs aufbauen.
- [x] Markierungen und anwaehlbare Objekte auf der gemeinsamen Karte darstellen.
- [x] Bodenursprung `(0,0)` waehlen und Objektpositionen bei wachsendem Mosaik stabil relativ dazu halten.
- [x] Spaet entdeckte Farbziele nach Verlassen des Kamerabilds behalten; Rueckkehr und laufendes Video bei beschaeftigtem Worker testen.
- [ ] Zuordnung und Positionen an getrennten realen Objektaufnahmen abnehmen.

Live-Entwicklungsmodus: `bash start_field_mapping.sh`, dann Kartierung
starten und Ursprung waehlen. Elf neue Tests pruefen Ursprung, Exporte,
Abweisungen und Hintergrundverarbeitung. Der synthetische Kontrolllauf
liefert zwei korrekte IDs, darunter ein erst spaeter sichtbares Ziel.
Noch begrenzte Teilkarten: 24 Schluesselbilder und vier Millionen Kartenpixel.
Grosse zusammenhaengende Feldkarten brauchen Kachel-/Teilkartenverwaltung
und weitere Driftpruefung.

Kontrollversuch: vier Perspektiven, 19 Beobachtungen, fuenf bekannte Ziele
als fuenf mehrfach gesehene IDs; ein einmaliges Stoerziel bleibt vorlaeufig.
Die echte Parkplatzkarte liefert ungepruefte Farbkandidaten, keine bestaetigten
Eimer. Start: `bash run_object_map.sh --show` im Sandboxordner.
Bedienung, Exporte und Grenzen: [Objektkarte](bodenstation/video_sandbox/OBJECT_MAP.md).

Abnahme: Mehrere bekannte Testobjekte erscheinen mit nachvollziehbarer
Zuordnung auf der gemeinsamen Karte. Wiederholte Sichtungen erzeugen keine
unbemerkten Duplikate. Fehlalarme, fehlende Objekte und Positionsfehler werden
an getrennten Referenzen ausgewiesen.

## 3. Kartenpositionen und geografischer Bezug

- [x] Herkunft, Achsen und Einheit der Pixelpositionen sowie fehlenden realen Genauigkeitsnachweis dokumentieren.
- [ ] Reale Positionsunsicherheit anhand unabhaengiger Referenzen bestimmen.
- [ ] Geeigneten Karten-/Bodenbezug mit bekannten Referenzen herstellen.
- [ ] Fuer GPS georeferenzierte Bezugspunkte oder eine geeignete Kombination aus
      Kamerakalibrierung, Kamerapose, Hoehe und Telemetrie verwenden.
- [ ] Abweichungen an unabhaengigen Kontrollpunkten pruefen.
- [ ] Beobachtungsgrenze und echte Feldgrenze unterscheiden; reale Feldkontur definieren und validieren.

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
