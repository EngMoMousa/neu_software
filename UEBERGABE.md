# Uebergabe

## Jetson-Autostart vorbereitet (12.11.2026)

Der zusätzliche [Autostart](jetson/AUTOSTART.md) installiert auf dem Jetson
einen Kamera-Dienst mit Warte-/Wiederanlaufüberwachung. Einmal dort im
aktualisierten Senderordner `bash install_autostart.sh` ausführen.
Die vorhandene Sender-Pipeline wurde nicht verändert. Lokale Überwachungstests
liegen vor; Installation und Boot-/Modemtest am echten Jetson sind noch offen.

## Flugarchiv vorbereitet (12.11.2026)

Start `bash start_first_flight.sh` im Sandboxordner speichert dekodierte
Jetson-Empfangsbilder, AVI-Vorschauen, automatische Kartenstände und
Mac-Diagnosen unter `erste Flug/<Sitzung>/`. Aufnahmeausfälle werden gezählt;
vorhandene Daten werden bei einem Neustart nicht überschrieben.
Anleitung: [Erster Flug](bodenstation/video_sandbox/ERSTER_FLUG.md).
Dies dokumentiert die vorbereitete Funktion, noch keinen durchgeführten Flug.

Dieses Paket enthaelt **nur Quellcode, Konfiguration und Dokumentation**.
Alle Dateien, die sich neu laden oder neu erzeugen lassen, wurden bewusst
weggelassen: Videos, Aufnahmen, Modellgewichte, virtuelle Umgebungen,
`node_modules` und Python-Caches.

Erzeugt mit [make_uebergabe.py](make_uebergabe.py).

## Live-Feldkartierung mit Nullpunkt (05.11.2026)

Der [neue Modus](bodenstation/video_sandbox/FIELD_MAPPING.md) verbindet
Livevideo, Hintergrund-Stitching, feste Ursprungswahl und mehrere
Farbzielpositionen. Start: `bash start_field_mapping.sh` im Sandboxordner.
Danach Kartierung starten und einen Bodenpunkt im ersten Kartenbild als
`(0,0)` waehlen. Exportiert werden Karte, Objektliste, relative Pixelpositionen,
Quellbilder/Matrizen und Konturen der aufgenommenen Bildflaeche.
174 Tests bestanden; spaetes Ziel und Rueckkehr synthetisch geprueft.
Echte Feld-/Eimerdaten, Meter/GPS, Feldgrenze und groessere Karten bleiben
weitere Entwicklungsschritte. Vor Wechsel der Liveanwendung vorhandene
Messdaten bei Bedarf exportieren und die bisherige Empfaengerinstanz schliessen.

## Echter direkter Jetson-Empfang bestaetigt (05.11.2026)

Der [Hardwaretest](bodenstation/JETSON_DIREKT.md) mit GStreamer 1.14.5,
USB-Kamera und Tailscale liefert jetzt direkt Bilder in die Mac-Analyse.
Zwei Mac-Korrekturen waren erforderlich: ICE-Kandidaten als separate
Nachrichten und DTLS-Serverrolle bei einem actpass-Angebot.
1.407 Bilder dekodiert, 914 analysiert; Livebild und anschliessender
bewusster Senderstopp vom Benutzer bestaetigt. Aktive Raten-Stichproben
liegen bei etwa 18,4 bis 20,2 Analysebildern/s. Kein Dauer- oder
Hardware-Latenznachweis. Auf dem Jetson ist kein neuer Senderordner noetig.

## Qualitaetspruefung an Bildreferenzen (03.11.2026)

Der [Bildreferenzvergleich](bodenstation/video_sandbox/MAP_QUALITY.md)
prueft fuenf Bodenmarkierungen und zwei Lampenkoepfe in 20 Rohbildbeobachtungen.
Bodenabweichung: 1,10 px Median, 2,85 px Maximum; Lampen: bis zu 39,48 px.
Das spricht fuer Hoehenparallaxe als Beitrag zu Lampen-Doppelkonturen,
belegt aber keine absolute Boden-/GPS-Genauigkeit. Die Markierungen sind
gepruefte Entwicklungsreferenzen, kein blinder Holdout. Start im Sandboxordner:
`bash run_map_quality.sh --show`. 160 Sandboxtests bestanden; alle sieben
Bildstellen und Rohbildansichten per Qt geprueft.

## Offline-Videokartierung (03.11.2026)

Da ein eigener Flug derzeit nicht moeglich ist, wird mit Probevideos
weiterentwickelt. [Videokartierung](bodenstation/video_sandbox/VIDEO_MAPPING.md)
ergänzt automatische Schluesselbildauswahl und Auswahlprotokolle. Start:
`bash run_video_mapping.sh --show` im Sandboxordner. Feld und Parkplatz
liefern Karten; Gewaechshaus-Schraegblick und bewusster Beschnitt zeigen
Grenzen, ein Wasserclip wird abgewiesen. 151 Sandboxtests bestanden.
Kein GPS- oder realer Bodengenauigkeitsnachweis; reale Fluege zurueckgestellt.

## Objektliste auf der gemeinsamen Karte (30.10.2026)

Der [Objektkarten-Prototyp](bodenstation/video_sandbox/OBJECT_MAP.md) verbindet
klassische blaue/rote Farberkennung, Quellbild-zu-Karte-Transformationen,
konservative Mehrfachzuordnung und anwaehlbare IDs mit CSV-/JSON-Exporten.
Start im Sandboxordner: `bash run_object_map.sh --show`.
Die Standarddemo ist ein synthetischer Kontrollversuch: fuenf bekannte Ziele
aus 19 Beobachtungen; ein einmaliges Stoerziel bleibt vorlaeufig. Im separaten
echten Parkplatzlauf werden nur ungepruefte Farbkandidaten gezeigt.
Echte Eimer, Bodenkontaktpunkte und GPS sind noch nicht abgenommen.
140 Sandboxtests mit geordnetem Qt-Testabbau bestanden; die neuen Ansichten
und jede Objekt-ID sind auch per simuliertem Kartenklick geprueft.

## Umgebungskarte durch Stitching

Der [aktualisierte Arbeitsplan](PROJEKTPLAN.md) umfasst die vollstaendige
Aufgabenstellung: Luftaufnahmen zusammenfuehren, unterschiedliche Objekte
erkennen, deren Karten-/GPS-Positionen bestimmen und ein ausgewaehltes Ziel
auf festgelegter Hoehe anfliegen. Der erste [Stitching-Prototyp](bodenstation/video_sandbox/STITCHING.md)
erzeugt aus sieben echten Luftaufnahmen eine 1332 × 563 Pixel grosse Karte
mit gespeicherten Quellframe-zu-Karte-Matrizen. Start im Sandboxordner:
`bash run_stitching.sh --show`. Noch keine GPS-Zuordnung oder
Flugsteuerung. Erhoehte Lampen zeigen sichtbare Parallaxe-Doppelkonturen.

## Direkter Jetson-Empfang ohne Browser

Der neue [WebRTC-Eingang](bodenstation/JETSON_DIREKT.md) uebergibt H.264-Bilder
ohne Browser-/JPEG-Bildbruecke an dieselbe Liveanalyse. Mac-Start:
`bash start_jetson_analysis.sh` in `bodenstation/video_sandbox`; Jetson-Start:
`RECEIVER_ID=pcB-direct bash start_browser_stream.sh` im vorhandenen
Senderordner. Es genuegt der Signaling-Dienst auf 8080. Das bisherige
Senderprogramm bleibt unveraendert. Lokaler H.264-/WebRTC-/Node-/Qt-Test
einschliesslich ausgeblendetem Fenster und Senderneustart bestanden;
Der kurze echte Jetson-/Tailscale-Lauf ist inzwischen bestaetigt;
kontrollierter Dauerbetrieb und reale Zielgenauigkeit stehen noch aus.

## Heimtest mit der Mac-Kamera

Ohne Jetson kann die [Mac-Kamera](bodenstation/MAC_KAMERA_TEST.md) dieselbe
Liveanalyse speisen. Aktueller Start: `bash start_mac_camera.sh` in
`bodenstation/video_sandbox`. Die direkte Quelle `mac_camera_native`
benoetigt keinen Browser, Port oder Tailscale und umgeht damit die beobachtete
`hidden`-Drosselung. 106 Sandbox- und 38 Node-Tests sowie ein synthetischer
Kameratreiber-/Qt-Lauf sind bestanden. Der Benutzer bestaetigt anschliessend,
dass der echte direkte Kameralauf nicht mehr haengt. Gemessene Dauerbildrate
und Zielerkennung stehen noch aus. Der bisherige Browser-Kameramodus bleibt
als Vergleich mit `browser_local_camera` erhalten.

## Ergaenzung: bestaetigter Liveempfang im Mac-Browser

Fuer den aktuellen Tailscale-Aufbau steht ein zusaetzlicher Browser-Empfaenger
bereit. Er nutzt den vorhandenen Signaling-Server auf Port 8080 und eine lokale
Oberflaeche auf Port 8081. Der vorbereitete Jetson-Start verwendet die bestaetigte
USB-Kamera ohne JPEG-Decoder mit YUY2, 640 × 480 und 30 fps.
Bedienung und Grenzen: [USB-Kamera im Mac-Browser](bodenstation/BROWSER_LIVE.md).
Der Benutzer bestaetigt die echte Kamerauebertragung und den erfolgreichen
Wiederanlauf nach Wechsel von Safari zurueck zum VS-Code-Browser im eigenen
Fenster. Safari ist in diesem Aufbau derzeit kein funktionierender Videoempfang.
Die genaue Safari-Ursache ist nicht isoliert. Kurze Raten-Stichproben sind
vorhanden; Verzoegerung und Dauerstabilitaet sind noch nicht gemessen.

Beim Wiedereinstieg zuerst [BROWSER_LIVE.md](bodenstation/BROWSER_LIVE.md) lesen.
Die vollstaendige [Live-Diagnose vom 29.10.2026](bodenstation/video_sandbox/LIVE_DIAGNOSE_2026-10-29.md)
enthaelt Safari-Befund, VS-Code-Rueckwechsel, Fehlerbehandlung und offene Punkte.

## Erweiterung: klassische Liveanalyse

Die [Liveanalyse mit Pixelkarte](bodenstation/LIVE_ANALYSE.md) uebernimmt optional
standardmaessig bis zu 20 Browserbilder/s (im Browser einstellbar) in die bestehende Sandbox. Start auf dem Mac:
`bash start_live_analysis.sh` in `bodenstation/video_sandbox`, dann im Browser
**Analyse einschalten**. Vor der Mac-Kamera-Erweiterung waren 136 automatische Tests bestanden. Ein synthetischer
HTTP-/GUI-Lauf prueft Erkennung, Export und Bildausfall. Ein getakteter Test
verarbeitet 80/80 synthetische Bilder. Nach dem erfolgreichen Browserwechsel
zeigt der reale Kontrollstand 45 angenommene und 44 verarbeitete Bilder bei
einem ersetzten Zwischenbild sowie eine Raten-Momentaufnahme von 20,2 Bilder/s.
Ein Dauerlauf und Ziel-Messpunkte am realen Versuchsobjekt stehen noch aus.
Die Liveanalyse hat jetzt ein erweitertes Protokoll und einen ZIP-Export
**Diagnose speichern**; automatische Sitzungslogs liegen im ignorierten
Ordner `bodenstation/video_sandbox/logs/`.

## Was drin ist

```text
bodenstation/
  signaling_server/   Node.js-WebSocket-Server fuer WebRTC-Signaling
  empfaenger/         Qt/GStreamer-Empfaenger mit YOLO (Originalstand)
  video_sandbox/      Bildverarbeitung und Kartierung ohne GStreamer
  sandbox/            WebRTC-Test ohne Jetson
  doku/               Dokumentation Kartierung inkl. Abbildungen und Messdaten
  *.md                Netzwerk-, Verbindungs- und Sandbox-Dokumentation
jetson/
  sender/             WebRTC-Sender fuer den Jetson
  telemetry_bridge/   Ansatz fuer Telemetriedaten
```

## Was fehlt und wie es zurueckkommt

| Fehlt | Wo | So kommt es zurueck |
|---|---|---|
| `yolov8n.pt`, `yolov8s.pt` | `bodenstation/models/` | `python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"` laedt das Modell und legt es im Arbeitsverzeichnis ab |
| `best.pt` (Modell des Vorgaengerprojekts, Klasse `Eimer`) | `bodenstation/empfaenger/runs/detect/train/weights/` | nur aus dem Originalprojekt; wird fuer den aktuellen Stand nicht gebraucht |
| Testvideo `prepared_*.mp4` | `bodenstation/video_sandbox/` | beliebiges Drohnenvideo mit `prepare_video.py` vorbereiten, siehe unten |
| `Output.avi` | `bodenstation/video_sandbox/` | entsteht neu, sobald in der GUI `Aufnehmen` gedrueckt wird |
| `.venv/` | `bodenstation/empfaenger/` | wird vom Startskript automatisch angelegt |
| `node_modules/` | `bodenstation/signaling_server/` | `npm install` |

Ohne Video und ohne Modell startet die Software trotzdem. Sie zeigt dann nur
kein Bild bzw. keine Erkennung.

## Einrichten

### 1. Signaling-Server

```powershell
cd bodenstation\signaling_server
npm install
.\start_server.ps1
```

### 2. Empfaenger (Original, braucht GStreamer/PyGObject)

```powershell
cd bodenstation\empfaenger
.\start_empfaenger.ps1
```

Das Skript legt beim ersten Start die virtuelle Umgebung an und installiert
`requirements.txt`. Fehlt PyGObject, bricht der Empfaenger mit
`Modul gi wurde nicht gefunden` ab. Dann stattdessen die Video-Sandbox nutzen.

### 3. Video-Sandbox (Bildverarbeitung und Kartierung)

Zuerst ein Drohnenvideo vorbereiten:

```powershell
cd bodenstation\video_sandbox
python prepare_video.py --input "C:\Pfad\zum\video.mp4" --max-height 720 --target-fps 30
```

Danach starten:

```powershell
.\start_video_sandbox.ps1
```

Das Startskript nimmt automatisch die neueste `prepared_*.mp4` im Ordner.

### 4. Jetson-Sender

```bash
cd jetson/sender
chmod +x install_jetson.sh start_sender.sh
./install_jetson.sh
export SIGNALING_URL=ws://IP_DER_BODENSTATION:8080
./start_sender.sh
```

## Wo weiterlesen

| Thema | Datei |
|---|---|
| Stand der Kartierung, Verarbeitungskette, Messwerte | [bodenstation/doku/KARTIERUNG.md](bodenstation/doku/KARTIERUNG.md) |
| Kartierung als lesbarer Bericht | [bodenstation/doku/kartierung_report.html](bodenstation/doku/kartierung_report.html) |
| WebRTC, Signaling, GStreamer, LTE-Situation | [bodenstation/NETZWERK_UND_KOMMUNIKATION.md](bodenstation/NETZWERK_UND_KOMMUNIKATION.md) |
| Verbindung Bodenstation und Jetson | [bodenstation/VERBINDUNG.md](bodenstation/VERBINDUNG.md) |
| Schritt-fuer-Schritt-Test mit Tailscale | [bodenstation/ANLEITUNG_TAILSCALE_TEST.md](bodenstation/ANLEITUNG_TAILSCALE_TEST.md) |
| Bedienung der Video-Sandbox, alle Parameter | [bodenstation/VIDEO_SANDBOX.md](bodenstation/VIDEO_SANDBOX.md) |

## Aktueller Kommunikationsstand (29.10.2026)

Mac (`macbook-pro-von-mo`, `100.89.99.65`) und Jetson (`mb-desktop`,
`100.64.225.27`) sind ueber Tailscale verbunden. Ping und Signaling-Porttest
sind erfolgreich. Nach dem Start des aktuellen Senderordners bestaetigt der
Benutzer das Livebild der USB-Kamera im Mac-Browser. Beim Wiedereinstieg den
funktionierenden Ablauf in [bodenstation/BROWSER_LIVE.md](bodenstation/BROWSER_LIVE.md)
und den Arbeitsstand in
[bodenstation/ANLEITUNG_TAILSCALE_TEST.md](bodenstation/ANLEITUNG_TAILSCALE_TEST.md) lesen.

## Offene Punkte

1. **Qualitaet der Liveverbindung.** Der grundlegende Empfang ueber Tailscale
   funktioniert laut Benutzer. Empfangsrate, Verzoegerung, Dauerstabilitaet und
   Wiederverbindung nach Unterbrechungen muessen noch erfasst werden.
2. **Kein TURN-Server konfiguriert.** Beide Programme setzen nur STUN. Faellt
   der direkte WebRTC-Pfad aus, gibt es keine Rueckfallebene. Die
   `turn-server`-Eigenschaft von `webrtcbin` wird nirgends gesetzt.
3. **Kartierung liefert noch Pixel, keine Meter.** Fuer echte Karten- oder
   GPS-Koordinaten fehlen Flughoehe, Kamerawinkel, Drohnen-GPS und eine
   Kalibrierung. Details in Kapitel 10 von `doku/KARTIERUNG.md`.
