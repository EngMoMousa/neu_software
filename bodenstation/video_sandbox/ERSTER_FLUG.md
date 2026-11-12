# Erste Flug – Aufnahmen, Karte und Logs gemeinsam sichern

Stand: 12.11.2026. Der zusätzliche Flugstart speichert die am Mac
dekodierten Jetson-Bilder, Kartenstände und Mac-Diagnosen gemeinsam.
Die normale Liveanalyse bleibt weiterhin ohne automatische Flugaufzeichnung nutzbar.

## Start vor dem Flug

Eine laufende Analyse zunächst nach Bedarf exportieren und schließen.
Nur einen Empfänger mit der ID `pcB-direct` betreiben. Den bekannten
Signaling-Server auf Mac-Port 8080 starten oder weiterverwenden.

Auf dem Mac:

```bash
cd /Users/momousa/FH/Projekte/Drohne/neu_software/bodenstation/video_sandbox
bash start_first_flight.sh
```

Auf dem Jetson nach Empfangsbereitschaft:

```bash
cd ~/Desktop/jetson/sender
RECEIVER_ID=pcB-direct bash start_browser_stream.sh
```

**Für diesen Modus ist keine Senderänderung erforderlich.** Die Aufzeichnung
beginnt automatisch mit dem ersten dekodierten Bild, auch wenn die Kartierung
noch ausgeschaltet ist. Die Speicherzeile oben zeigt den tatsächlichen Ordner,
gespeicherte/empfangene Bilder, Warteschlange und fehlende Bilder.
Vor dem Flug einen kurzen Bodenversuch durchführen und prüfen, dass
der Speicherzähler steigt und keine rote Fehlermeldung erscheint.

Die Kartierung erst bei geeigneter stabiler Bodenansicht starten und den
Bodenursprung wählen. Ohne **Kartierung starten** entstehen Aufnahmen und Logs,
aber keine Umgebungskarte. Ohne erfolgreiche Bodenregistrierung wird keine
brauchbare Karte behauptet. Bedienung: [FIELD_MAPPING.md](FIELD_MAPPING.md).

## Ablage

```text
neu_software/
  erste Flug/
    JJJJMMTT_HHMMSS_eindeutigeKennung/
      session.json                  Zähler, Fehler, Kartenliste und Abschlussstatus
      LESEN.txt                     Bedeutung und Grenzen der Dateien
      frames.csv                    Zeit-/Quellbezug und SHA-256 jedes Bildes
      frames/                       Verlustfreie PNGs ohne Analyse-Overlay
      videos/                       Abspielbare MJPEG-AVI-Abschnitte
      karten/
        teilkarte_001/
          stand_0001/               Mosaik, Objektkarte, CSV/JSON, Bilder, Matrizen …
          stand_0002/
        teilkarte_002/              Falls eine neue Teilkarte begonnen wurde
      logs/
        live_analysis.jsonl         Vollständiges Mac-Sitzungslog ohne Rotation
        diagnose.zip                Diagnosepaket nach normalem Beenden
      konfiguration/
        field_profile.json          Tatsächlich verwendetes Farbprofil
        version.json                Startoptionen und Code-/Profilprüfsummen
```

Der gewünschte Hauptordner heißt genau **`erste Flug`**. Jeder Programmstart
erzeugt einen neuen Unterordner, damit vorhandene Flugdaten erhalten bleiben.
Aufzeichnungen werden lokal gespeichert und durch `.gitignore` vom Git-Push
ausgeschlossen. Quellcode und Bedienungsanleitung können auf GitHub liegen,
ohne die Flugaufnahmen mit hochzuladen.

## Was wird aufgezeichnet?

- Jeder vom direkten WebRTC-Empfänger dekodierte Frame wird vor der
  Analyseauswahl und vor der Prüfung auf doppelte/fehlende RTP-Zeit angeboten.
  Die Aufnahme läuft unabhängig vom Anzeigen einer Maske oder eines Overlays.
- PNGs behalten die BGR-Bilddaten des dekodierten Frames ohne Größenänderung.
  Der ursprüngliche H.264-Strom ist bereits komprimiert; dies sind keine
  ursprünglichen Sensor-Rohdaten oder an Bord aufgezeichneten Originalvideos.
- `frames.csv` enthält Frameindex, Stream-ID, RTP-Zeit, Empfangszeit,
  Bildabmessungen, Dateipfad und Prüfsumme. Die Empfangszeit ist keine
  gemessene Sensoraufnahmezeit oder Ende-zu-Ende-Latenz.
- Die AVI-Dateien sind zusätzliche MJPEG-Vorschauen in Abschnitten von maximal
  300 Bildern, nominell mit 30 Bildern/s. Bei Stream-/Auflösungswechsel beginnt
  ein neuer Abschnitt. Die AVI-Abspieldauer bildet Unterbrechungen und variable
  Empfangsraten nicht exakt ab; für Auswertungen die CSV-Zeiten verwenden.
- Kartenstände werden beim ersten erfolgreichen Kartenaufbau, danach bei
  Verarbeitung weiterer Bilder etwa alle 30 Sekunden, nach Ursprungswahl,
  vor einer neuen Teilkarte und beim normalen Beenden gesichert.
  Gesichert werden die vorhandenen erfolgreich verarbeiteten Zustände;
  noch wartende Analysebilder sind keine fertigen Kartenmessungen.
- Exportierte Konturen bezeichnen beobachtete Bildfläche. Koordinaten sind
  weiterhin lokale Pixel, keine geprüften Meter-, GPS- oder Feldgrenzen.

## Nach der Landung

1. Jetson-Sender stoppen.
2. Kurz warten, bis in der Mac-Speicherzeile keine Bilder mehr warten.
3. **Flug beenden und sichern** anklicken, das Mac-Analysefenster normal schließen
   oder im zugehörigen Terminal `Strg+C` drücken.
   Dadurch werden die restlichen Bilder geschrieben, das letzte Vorschauvideo
   geschlossen und der letzte vorhandene Kartenstand sowie die Diagnose gesichert.
4. Den im Fenster/Terminal genannten Sitzungsordner öffnen und `session.json`
   prüfen: `finalized: true` bezeichnet den normalen Abschluss.
   `all_decoded_frames_saved: true` bestätigt, dass alle angebotenen dekodierten
   Bilder gespeichert wurden. Zusätzlich `errors`, `dropped` und `failed` prüfen.
5. Bei `maps: []` wurde keine Karte gesichert. Dann anhand des Logs prüfen,
   ob Kartierung aktiviert war und Bodenregistrierungen erfolgreich waren.
6. Den gesamten Sitzungsordner zusätzlich sichern, beispielsweise auf einer
   externen Festplatte. Aufbau, Flugweg und bekannte Eimerpositionen ergänzen.

Verbindungsabbruch löscht vorhandene Dateien nicht; die Sitzung wartet auf
neue Bilder. Nach einem neuen Stream kann die alte Karte nicht still weiter-
verwendet werden: neue Teilkarte beginnen. Die Aufnahme unterscheidet die Streams.
Bei Absturz/erzwungenem Beenden bleiben fertige PNGs, CSV-Zeilen, Logs und ältere
Kartensicherungen nutzbar. `NICHT_ABGESCHLOSSEN.txt` bleibt dann erhalten;
die jüngsten gepufferten Bilder und der letzte noch nicht gesicherte Kartenstand
können fehlen. Ein zuletzt offener AVI-Abschnitt kann unvollständig sein.

## Speicher und Vollständigkeit

Verlustfreie Einzelbilder benötigen erheblich mehr Speicher als H.264.
Die PNGs werden zugunsten der Schreibgeschwindigkeit ohne Kompression
gespeichert. Bei 640 × 480 und 30 Bildern/s sind allein dafür etwa
1,7 GB pro Minute einzuplanen, zuzüglich Vorschauvideos und Kartenständen.
Vorher freien Speicher prüfen; der Verbrauch hängt stark vom Bildinhalt ab.
Die begrenzte Warteschlange hält maximal 120 Frames. Ist die Festplatte zu
langsam oder zu voll, werden Ausfälle gezählt und im Fenster rot angezeigt;
die Liveanzeige soll nicht auf die Festplatte warten müssen. Für Bilder gilt
eine freie Speicherreserve von 512 MiB. Die Fehleranzeige und Zähler bleiben
entscheidend – eine vorhandene Datei allein beweist keine vollständige Aufnahme.

Nicht über Funk angekommene Frames kann der Mac nicht sichern. Ebenso sind
Jetson-Systemlogs, Flugsteuerungslogs und Telemetrie keine automatisch im
Mac-Archiv enthaltenen Daten. Für vollständige Borddaten zusätzlich die
Aufzeichnung der Flugplattform verwenden, sofern vorhanden.

Optional den Jetson-Sender direkt mit Terminalprotokoll starten:

```bash
cd ~/Desktop/jetson/sender
set -o pipefail
RECEIVER_ID=pcB-direct bash start_browser_stream.sh 2>&1 | tee "$HOME/erste_Flug_sender_$(date +%Y%m%d_%H%M%S).log"
```

Dieses Log nach dem Flug in `logs/` des passenden Mac-Sitzungsordners kopieren.
Ein automatischer Zugriff auf Jetson-Dateien wurde nicht eingerichtet.

## Prüfung des neuen Ablaufs

```bash
.venv/bin/python -X faulthandler run_tests.py --module test_flight_archive
```

Die Tests prüfen Bild-/Prüfsummenintegrität, abspielbare AVI-Dateien,
Aufzeichnung vor Analyseauswahl, getrennte Neustarts/Streams, volle Warteschlange,
Speicherfehler, laufend lesbare Dateien, Karten-/Ursprungssicherungen und
GUI-Abschluss. Ein zusätzlicher lokaler H.264-/WebRTC-/Node-/Qt-Versuch prüft
die Aufnahme über den tatsächlichen Empfangspfad. Das ist noch kein
Nachweis für eine vollständige reale Flugaufzeichnung über Mobilfunk.

Prüfstand 12.11.2026: 185 Tests in 18 Modulen ohne Fehler oder übersprungene
Tests; davon 11 neue Archivtests. Ein separater synthetischer Speichertest
sichert 300 Bilder mit 640 × 480 bei 30 Bildern/s ohne Ausfälle; maximal
zwei wartende Bilder beobachtet. Dies ist ein kurzer lokaler Speichertest,
kein Flug-/Mobilfunk-Dauerlauf. [Prüfnachweis](test_results/first_flight_archive_validation/summary.json).
