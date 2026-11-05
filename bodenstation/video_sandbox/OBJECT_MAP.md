# Farbziele auf der Umgebungskarte

Stand: 30.10.2026. Der zweite Offline-Prototyp verbindet die klassische
Farberkennung mit der gemeinsamen Stitching-Karte: Einzelbeobachtungen
erhalten Kartenpixel, werden vorsichtig zusammengefuehrt und lassen sich
mit ihrer Herkunft auswaehlen. Die Zielarten sind vorerst **blaue und rote
Farbflaechen**, keine verifizierten Eimerklassen.

## Start und Bedienung

Vom Projektordner auf dem Mac:

```bash
cd bodenstation/video_sandbox
bash run_object_map.sh --show
```

Der Standardlauf ist ein vollstaendig lokal erzeugter, deutlich beschrifteter
**synthetischer Kontrollversuch**. Er benoetigt weder Jetson noch Kamera oder
Netzwerk. Die gespeicherten Ergebnisse werden vor erneutem Oeffnen anhand
ihrer Pruefsummen und der Code-/Profilherkunft kontrolliert.

- Auf eine Markierung oder Tabellenzeile klicken: ID, Kartenposition und
  zugehoerige Einzelbeobachtungen mit Quellframe erscheinen rechts.
- Die Auswahl oben wechselt zwischen Objektkarte, Einzelbeobachtungen,
  Grundkarte, Quellbild-Overlays und den einzelnen Farbmasken.
- Mausrad vergroessert; Ziehen verschiebt; **Einpassen** zeigt die ganze Karte.
- Grau und `?` kennzeichnen vorlaeufige Ziele. Mehrfach gesehen bedeutet
  mindestens zwei verschiedene Quellbilder, keine bestaetigte Objektart.

Der bereits ausgefuehrte Lauf auf echten Parkplatzaufnahmen ist separat:

```bash
bash run_object_map.sh --map-dir test_results/stitching_parking \
  --output-dir test_results/object_map_parking_candidates --show
```

Ein neuer Profil- oder Codeversuch braucht einen neuen `--output-dir`, zum
Beispiel `/tmp/mein_objektkarten_test`. Vorhandene Nachweise werden nicht
automatisch ueberschrieben. Eigene Eingaben muessen als verifiziertes
[Stitching-Buendel](STITCHING.md) mit Quellbildern und Transformationen vorliegen.

## Verarbeitung

1. **Quellen pruefen:** Manifest, verlustfreie Arbeitsbilder, Pixelpruefsummen,
   eindeutige Quellframe-Indizes und konsistente Transformationsmatrizen.
2. **Farben segmentieren:** leichte Glaettung, HSV-Farbfenster und morphologisches
   Oeffnen/Schliessen. Rot hat zwei Bereiche um den Hue-Uebergang. Mindest-
   saettigung grenzt Grau/Weiss ab; die Helligkeitsgrenze bezieht sich auf HSV-V,
   damit dunkles, gesaettigtes Blau nicht schon am Grauwertfilter scheitert.
3. **Konturen filtern:** Flaeche, Seitenverhaeltnis und Solidity; angeschnittene
   Konturen am Bildrand werden verworfen. Abweisungsgruende bleiben im Bericht.
4. **Messpunkt projizieren:** Konturflaechen-Schwerpunkt aus genau dem analysierten
   Arbeitsbild mit dessen `working_frame_to_map` in Kartenpixel uebertragen.
   Die Originalbild-Matrix darf nicht direkt fuer verkleinerte Arbeitsbilder
   verwendet werden. Ungueltige Kartenflaechen werden abgewiesen.
5. **Sichtungen zuordnen:** gleiche Farbe, passende projizierte Flaeche und
   Abstand zur bisherigen Medianposition sowie ersten Beobachtung pruefen.
   Beidseitig eindeutige naechste Nachbarn erhalten dieselbe ID. Pro Quellbild
   kann genau eine Beobachtung ein Ziel stuetzen. Mehrdeutige Beobachtungen
   bleiben ohne Objekt-ID erhalten; sie werden nicht geraten.
6. **Darstellen und exportieren:** ID, Medianposition, Status, Quellbilder,
   Einzelbeobachtungen und beobachtete Streuung speichern.

Parameter: [map_colors.json](profiles/map_colors.json). Der Entwicklungsstand
verwendet 12 px Zuordnungsradius, 3 px Eindeutigkeitsabstand, maximal Faktor
2,5 Flaechenunterschied und mindestens zwei Quellbilder fuer `confirmed`.
Diese Werte sind noch nicht anhand echter Eimeraufnahmen eingestellt.
IDs sind innerhalb desselben reproduzierbaren Kartenlaufs stabil; sie sind
keine globale Identitaet zwischen unabhaengigen Kartenlaeufen.

Grundlagen: OpenCV beschreibt die
[HSV-Segmentierung mit inRange](https://docs.opencv.org/4.x/da/d97/tutorial_threshold_inRange.html)
und [Konturmomente, Flaechen und konvexe Huelle](https://docs.opencv.org/4.x/dd/d49/tutorial_py_contour_features.html).

## Ausgefuehrte Nachweise

| Lauf | Befund | Aussagegrenze |
|---|---|---|
| Synthetische Ebene, vier perspektivische Ansichten | 19 Beobachtungen; alle fuenf bekannten statischen Ziele als fuenf mehrfach gesehene IDs; ein einmaliges rotes Stoerziel bleibt vorlaeufig | Kontrollierte Farben und Geometrie, keine echten Eimer |
| Synthetische Positionen | Groesste Abweichung 0,124 Kartenpixel gegen unabhaengig bekannte Zielpositionen | Keine reale Boden-/GPS-Genauigkeit |
| Negativkontrollen | Gelber Marker kein Farbziel; langgestreckte und randangeschnittene blaue Flaechen abgewiesen | Kein umfassender Realwelt-Fehlalarmtest |
| Echter Parkplatz, sieben Aufnahmen | 76 Beobachtungen; 16 mehrfach gesehene Farbkandidaten, elf vorlaeufige, zwei nicht eindeutig zuordenbare Beobachtungen | Auch Autos und Gebaeudeteile reagieren auf Farbfenster; keine Referenzlabels, keine Eimer-Erkennungsquote |
| Qt-Pruefung | 15 bzw. 24 Ansichten; alle sechs bzw. 27 IDs per Liste und echtem simuliertem Mausklick geprueft | Softwarepruefung mit Offscreen-Darstellung |
| Wiederholung | 19 zentrale synthetische Exportdateien bytegleich in frischem Ergebnisordner | Gleiche Softwareumgebung |

Die Perspektiven des Kontrollversuchs sind unabhaengig vorgegeben. Die
erwarteten Kartenpositionen stammen aus dieser bekannten Ebene und dem
gemeinsamen Kartenursprung, nicht aus den geschaetzten Bild-zu-Karte-Matrizen.
Der Versuch variiert Ansicht und Helligkeit und komprimiert ein Bild als JPEG.

Ergebnisse: [synthetische Zusammenfassung](test_results/object_map_synthetic/summary.json),
[synthetische GUI](test_results/object_map_synthetic/viewer_gui.png),
[Parkplatz-Zusammenfassung](test_results/object_map_parking_candidates/summary.json),
[Parkplatz-GUI](test_results/object_map_parking_candidates/viewer_gui.png).

Automatische Pruefung im Sandboxordner:

```bash
.venv/bin/python -X faulthandler run_tests.py
```

140 Tests bestanden, Prozess mit Status 0 beendet. Pruefprotokoll und
Wiederholungsnachweis: [Validierung](test_results/object_map_validation/summary.json).

Seit 05.11. fuehrt der Runner jedes Testmodul in einem eigenen Prozess aus
und zerstoert dessen Qt-Testanwendung vor der Python-Finalisierung. Der
vollstaendige aktuelle Lauf besteht mit 163 Tests in 16 Modulen ohne
Fehler oder uebersprungene Tests. Beim direkten `unittest discover`
wurde nach 140 erfolgreichen Testfaellen ein Absturz beim spaeten Zerstoeren
alter Qt-Listenelemente beobachtet. Die neue Objektkarten-App hat ihre
separaten GUI-Prueflaeufe sauber beendet.

## Dateien und Bedeutung der Position

Jeder Ergebnisordner enthaelt:

- `objects.json`: Profil, Herkunft, Objektliste, alle Beobachtungen und Abweisungen.
- `objects.csv`: eine Zeile je Zielhypothese, Kartenposition und Status.
- `observations.csv`: Messpunkt im Arbeitsbild und auf der Karte, Quellframe,
  Zuordnungsentscheidung und Objekt-ID, falls eindeutig.
- `base_map.png`, `object_map.png`, `observations_map.png`, Quellbild-Overlays
  und getrennte Masken; `manifest.json` sichert die gespeicherten Dateien.
- `summary.json` und bei der GUI-Pruefung `gui_check.json`/`viewer_gui.png`.
- Beim Kontrollversuch zusaetzlich `input_map/` mit Bildern, Transformationen
  und bekannten Referenzpositionen.

Koordinaten: Pixel, Ursprung links oben, x nach rechts und y nach unten,
Ausrichtung des ersten Bilds. Der Konturschwerpunkt ist **kein verifizierter
Bodenkontaktpunkt**. Die Streuung der Sichtungen beschreibt deren Konsistenz,
nicht den absoluten Positionsfehler. Ein statischer Farbteil auf einem
erhoehten Objekt kann wegen Parallaxe mehrere Positionen erzeugen. Bewegte
Ziele und Kameraverzeichnung sind hier noch nicht gesondert modelliert.

Dieser Stand ist eine separate Offline-Erweiterung. Liveempfang und dessen
bisheriges weisses Profil sowie eingefrorene Boots-/Transfernachweise bleiben
unveraendert. Es gibt noch keine automatische Live-Mosaikkarte, keine
GPS-Georeferenzierung und keine Flugbefehle.

## Naechster fachlicher Schritt

Echte, ueberlappende Aufnahmen mehrerer bekannter blauer Eimer und mindestens
einer zweiten Versuchsobjektart erfassen. Dazu aehnlich gefaerbte Stoerobjekte
und Szenen ohne Ziel sowie unabhaengige Positionsreferenzen aufnehmen.
Erst damit Profile einstellen, Identitaeten und Fehlalarme getrennt bewerten
und einen geeigneten Bodenmesspunkt festlegen. Anschliessend den metrischen
Karten-/GPS-Bezug herstellen; Zielanflug folgt als getrennte Stufe.
