# Live-Feldkarte mit festem Ursprung und Objektpositionen

Ergänzung 12.11.2026: Für die gemeinsame Speicherung von Empfangsbildern,
Kartenständen und Logs den [Flugstart](ERSTER_FLUG.md) mit
`bash start_first_flight.sh` verwenden. Der normale Start unten zeichnet
weiterhin kein vollständiges Empfangsvideo auf.

Stand: 05.11.2026. Das Ziel ist die vom Benutzer beschriebene Kette:
Startpunkt auf dem Boden als `(0,0)` festlegen, waehrend der Bewegung eine
Umgebungskarte aufbauen, spaeter auftauchende Objekte kartieren und ihre
Positionen auch nach Verlassen des Kamerabilds behalten.

Der neue Entwicklungsmodus verbindet dafuer Liveempfang, klassische
Farbsegmentierung, inkrementelles Stitching und eine Objektliste. Der
direkte Jetson-Empfang ist am echten Aufbau bestaetigt. **Die neue
Feldkartierung ist bisher im kontrollierten synthetischen Ablauf und mit
GUI-/Worker-Tests geprueft; der reale Feld-/Eimertest steht noch aus.**

## Ziel und derzeitiger Umfang

| Gewuenschtes Verhalten | Stand |
|---|---|
| Fester Startpunkt `(0,0)` | Sichtbare Bodenstelle im ersten registrierten Bild auf der Karte auswaehlbar |
| Kamera bewegt sich, Karte waechst | Gepruefte Schluesselbilder werden im Hintergrund registriert und zusammengefuegt |
| Eimer taucht spaeter auf | Blaue Farbflaeche wird erkannt und bei gueltiger Registrierung auf die Karte uebertragen |
| Objekt bleibt auf Karte | Sichtungen werden zu IDs zusammengefuehrt; Position bleibt nach Verschwinden aus dem Bild erhalten |
| Position relativ zum Start | `(x,y)` in Pixeln des ersten Arbeitsbilds; x nach rechts und y nach oben |
| Flaeche und Konturen | Gueltige aufgenommene Bildflaeche samt Aussenkonturen und Loechern exportierbar |
| Meter, GPS und echte Feldgrenze | Weitere Referenzen/Kalibrierung beziehungsweise fachliche Grenzdefinition erforderlich |

Die im bisherigen Livefenster gezeigte Zielspur enthielt Kameraeigenbewegung.
Die neue Objektliste verwendet dagegen registrierte Kartenpositionen.
Eine kleine helle Markierung auf einem blauen Eimer im bisherigen weissen
Profil war noch kein Nachweis, dass der ganze Eimer als Objekt erkannt war.

## Start am realen Aufbau

1. Bei Bedarf Messpunkte/Frameprotokoll der bisherigen Liveanalyse exportieren
   und deren Fenster schliessen, bevor eine zweite Instanz mit derselben
   Empfaenger-ID gestartet wird. Die Entwicklung beendet keine laufende
   Sitzung mit ungespeicherten Messdaten automatisch.
2. Signaling auf Mac-Port 8080 weiterverwenden. Auf dem Mac:

   ```bash
   cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
   bash start_field_mapping.sh
   ```

3. Bereitschaft abwarten, dann den Jetson-Sender im Senderordner neu starten:

   ```bash
   RECEIVER_ID=pcB-direct bash start_browser_stream.sh
   ```

   Der Senderordner braucht fuer die Feldkartierung keine Aenderung.
4. Im neuen Register **Feldkarte** auf **Kartierung starten** klicken.
   Fuer das Startbild eine ausreichend strukturierte, weitgehend ebene
   Bodenflaeche aufnehmen. Einfarbiger Boden mit nur einem Eimer liefert
   gegebenenfalls keine brauchbare Bodenregistrierung.
5. Sobald die erste Kartenaufnahme vorhanden ist: **Ursprung waehlen**,
   dann eine sichtbare Bodenstelle innerhalb des ersten Sichtbereichs auf
   der Karte anklicken. Vorher zeigt die Objektliste bewusst keine
   erfundenen relativen Koordinaten an.
6. Kamera langsam bewegen und Ueberlappung erhalten. Das Livebild zeigt
   Farbziel-Overlay, Farbmaske oder Rohbild. Die Karte aktualisiert sich
   mit geprueften Stichproben im Hintergrund und kann langsamer als das
   Kamerabild sein.
7. Ein Ziel in der Tabelle waehlen: ID, relative Position, Anzahl der
   registrierten Sichtungen und letzte Quellzeit werden angezeigt.
8. **Karte exportieren** schreibt in einen neuen leeren Ordner. Vor einer
   **Neuen Teilkarte** gegebenenfalls den aktuellen Stand exportieren.

Die Kartierung kann separat pausiert werden. Karte und Ziele bleiben dann
erhalten, waehrend der Bildempfang weiterlaeuft. Ein neuer Stream nach
Sender-/Empfaengerneustart wird nicht still mit der alten Karte vermischt;
dafuer eine neue Teilkarte beginnen.

## Koordinaten und Ursprung

Intern bleiben alle Messpunkte im Koordinatensystem des ersten
registrierten Arbeitsbilds verankert. Der fuer das Mosaik benoetigte
Bildversatz kann sich beim Wachsen nach links/oben aendern. Dieser reine
Darstellungsversatz veraendert weder Ursprung noch gespeicherte
Objektpositionen.

Fuer den gewaehlten Ursprung `(ox,oy)` und einen registrierten Punkt
`(ax,ay)` gilt: `x = ax - ox`, `y = oy - ay`. Positive y-Werte zeigen
somit nach oben. Die Achsenrichtung stammt aus der ersten Aufnahme;
Norden ist damit noch nicht bekannt. Der Ursprung ist eine sichtbare
Bodenreferenz und nicht automatisch der GPS-Startpunkt oder die 3D-Pose
der Drohne.

Hier bedeutet Objektposition die zweidimensionale Lage. Orientierung,
Hoehe und eine vollstaendige 3D-Pose werden nicht geschaetzt. Der sichtbare
Farbkontur-Schwerpunkt ist zudem kein nachgewiesener Bodenkontaktpunkt
eines erhoehten Eimers; Hoehenparallaxe bleibt zu beruecksichtigen.

## Verarbeitung und Arbeitsgrenzen

- Das aktuelle blaue Entwicklungsprofil steht in
  [field_blue.json](profiles/field_blue.json). Es verwendet HSV, Morphologie,
  Flaechen-, Form- und Randpruefungen. Der groessere Flaechenbereich erfasst
  auch naehere blaue Ziele. Blau gefaerbte Kleidung oder andere Gegenstaende
  koennen ebenfalls reagieren: noch keine trainierte Eimerklasse.
- Farbzielbereiche werden fuer die Bodenmerkmale erweitert ausgeblendet.
  Der Eimer selbst soll die Registrierung des Bodens nicht bestimmen.
- SIFT, gegenseitige Merkmalszuordnungen, RANSAC, zurueckgehaltene Paare,
  Verteilung und Geometriepruefungen registrieren ein Stichprobenbild zur
  letzten passenden Aufnahme. Ein begrenzter Rueckgriff auf erste/mittlere
  Schluesselbilder erlaubt auch Rueckkehr zu frueheren Ansichten.
- Bei zu wenig neuer Flaeche wird kein zusaetzliches Kartenbild angehaengt.
  Gueltig registrierte Farbzielbeobachtungen werden trotzdem gespeichert.
  Ein neu entdecktes Ziel ausserhalb der bisherigen Kartenflaeche kann
  die Aufnahme eines Schluesselbilds ausloesen.
- Ein Hintergrundthread haelt hoechstens ein wartendes Bild. Neuere
  Stichproben ersetzen wartende aeltere. SIFT, Homographien, Mosaik und
  Export laufen dort; die Kameraanzeige wartet nicht auf eine Registrierung.
- Der Entwicklungsstand verwendet 0,75 s Mindestabstand, maximal 640 Pixel
  Arbeitsbreite, 24 Schluesselbilder, 600 Pruefbilder und vier Millionen
  Kartenpixel. Grenzen und abgewiesene Bilder werden angezeigt/protokolliert.

Damit ist noch keine unbegrenzt grosse oder beliebig lange gesamte
Feldkartierung zugesichert. Nicht aufgenommene, abgewiesene oder wegen
Arbeitsgrenzen ausgelassene Bereiche sind nicht als kartiert nachgewiesen.
Fuer groessere Felder folgen speicherbare, zusammenfuehrbare Teilkarten
beziehungsweise eine Kachelverwaltung und weitergehende Driftbehandlung.

## Kontrollversuch und Tests

```bash
.venv/bin/python run_field_mapping_demo.py --show
```

Die deutlich beschriftete synthetische Ebene enthaelt zwei blaue Marker.
Sechs Ansichten bewegen sich zuerst nach links, dann nach rechts und
zurueck. Der zweite Marker wird erst in Ansicht 3 sichtbar, zweimal gesehen
und bleibt nach der Rueckkehr in Ansicht 5 auf der Karte, obwohl er im
aktuellen Bild nicht mehr sichtbar ist.

| Bekanntes Ziel | Erwartete Position relativ zum Ursprung | Ergebnis |
|---|---|---|
| Fruehes Ziel | `(-10, 0)` px | eine ID, vier Sichtungen |
| Spaetes Ziel | `(500, -120)` px | zweite ID, zwei Sichtungen; bleibt nach Rueckkehr erhalten |

Die groesste Abweichung gegen die unabhaengig vorgegebene synthetische
Geometrie liegt unter 0,05 px. Das ist ein Software-/Geometriekontrollversuch,
keine reale Erkennungs- oder Bodengenauigkeit.

Elf neue Tests pruefen spaet auftauchende und spaeter unsichtbare Ziele,
wachsenden Kartenursprung, Ursprungsaenderungen, unzureichenden Boden,
fehlgeschlagene Registrierung, Streamwechsel, Arbeitsgrenzen, Export und
Threadverhalten. Ein absichtlich blockierter Kartenworker hindert die
GUI nicht daran, 15 Kamerabilder zu verarbeiten. Ein Qt-Maustest
waehlt den Ursprung auf der Karte und prueft ihn anschliessend im Export.

Gesamtlauf: `.venv/bin/python -X faulthandler run_tests.py`.
Belege: [synthetische Pruefung](test_results/live_field_map_synthetic/validation.json),
[GUI](test_results/live_field_map_synthetic/viewer_gui.png),
[kleinere Ansicht](test_results/live_field_map_synthetic/viewer_small.png),
[Test-/Replay-Nachweis](test_results/live_field_map_validation/summary.json).

## Export

`summary.json` beschreibt Ursprung, Einheiten, Quelle, Arbeitsgrenzen und
Codeherkunft. `objects.json` und `objects.csv` enthalten IDs, Positionen
relativ zum Ursprung, Sichtungen und letzte Quellzeiten. Unklare
Zuordnungen bleiben in den Einzelbeobachtungen erhalten.

`mosaic.png`, `object_map.png`, gueltige Maske, Ueberdeckung und verlustfreie
Schluesselbilder dokumentieren die Darstellung. `transforms.json` speichert
Empfangsbild-zu-Arbeitsbild-, Arbeitsbild-zu-Anker- und Canvas-Matrizen.
`sample_ids` bezeichnen registrierte Stichproben; sie sind keine PNG-
Schluesselbildnummern. Die Zuordnung zur Quelle erfolgt ueber deren
Frameindex und Quellzeit.

`coverage_contours.json` beschreibt ausschliesslich die aufgenommene
Bildflaeche mit Konturen und Loechern in lokalen Pixeln. Diese Datei ist
bewusst keine GPS-GeoJSON-Datei und keine verifizierte Feldgrenze.
`decisions.json` und `manifest.json` sichern Entscheidungen und Exporte.
Das neue Live-Exportformat ist vom bisherigen Offline-Stitching-Buendel
getrennt. Empfangene Bilder koennen bereits auf dem Weg zur Analyse
verkleinert sein; ihre Koordinaten sind keine behaupteten rohen Sensorpixel.

## Weiter bis zur eigentlichen Feldkarte

1. Neuen Modus am realen Bodenaufbau pruefen: strukturierte Flaeche,
   mehrere bekannte blaue Eimer und Gegenproben ohne Eimer. Langsame
   Kamerabewegung ueber einem Tisch/Boden reicht fuer diesen ersten Test.
2. Messpunkt und Erkennungsprofil anhand echter Ziele bewerten; Positionen
   an separaten Referenzen pruefen. Farbklasse und Objektart unterscheiden.
3. Metrischen Bodenbezug mit geeigneten Referenzpunkten/Kamerakalibrierung
   herstellen. Der bereits vorhandene [Ebenenkalibrierungsansatz](KALIBRIERUNG.md)
   ist eine Grundlage; ein einzelner Nullpunkt liefert noch keinen Massstab
   oder eine allgemeine perspektivische Entzerrung.
4. Groessere Karten, Rueckkehr und Schleifen mit Driftpruefung, Kacheln und
   nachvollziehbarer Teilkartenverknuepfung ausbauen.
5. Echte Feldgrenze gesondert definieren/erkennen und validieren. Fuer GPS
   passende geografische Bodenreferenzen oder kalibrierte Kamera-/Pose-/
   Telemetriedaten einbeziehen. Die Drohnen-GPS-Position ist nicht automatisch
   die Objektposition.

Ein spaeterer Anflug bleibt ein getrenntes Teilziel des
[Projektplans](../../PROJEKTPLAN.md). Die neue Feldkarte sendet keine Flugbefehle.
