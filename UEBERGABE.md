# Uebergabe

Dieses Paket enthaelt **nur Quellcode, Konfiguration und Dokumentation**.
Alle Dateien, die sich neu laden oder neu erzeugen lassen, wurden bewusst
weggelassen: Videos, Aufnahmen, Modellgewichte, virtuelle Umgebungen,
`node_modules` und Python-Caches.

Erzeugt mit [make_uebergabe.py](make_uebergabe.py).

## Ergaenzung: bestaetigter Liveempfang im Mac-Browser

Fuer den aktuellen Tailscale-Aufbau steht ein zusaetzlicher Browser-Empfaenger
bereit. Er nutzt den vorhandenen Signaling-Server auf Port 8080 und eine lokale
Oberflaeche auf Port 8081. Der vorbereitete Jetson-Start verwendet die bestaetigte
USB-Kamera ohne JPEG-Decoder mit YUY2, 640 × 480 und 30 fps.
Bedienung und Grenzen: [USB-Kamera im Mac-Browser](bodenstation/BROWSER_LIVE.md).
Der Benutzer bestaetigt die echte Kamerauebertragung vom Jetson auf den Mac.
Empfangsrate, Verzoegerung, Dauerstabilitaet und Wiederanlauf sind noch nicht gemessen.

## Erweiterung: klassische Liveanalyse

Die [Liveanalyse mit Pixelkarte](bodenstation/LIVE_ANALYSE.md) uebernimmt optional
standardmaessig bis zu 20 Browserbilder/s (im Browser einstellbar) in die bestehende Sandbox. Start auf dem Mac:
`bash start_live_analysis.sh` in `bodenstation/video_sandbox`, dann im Browser
**Analyse einschalten**. 131 automatische Tests sind bestanden. Ein synthetischer
HTTP-/GUI-Lauf prueft Erkennung, Export und Bildausfall. Der Benutzer meldet Bilder in der Analyse, dort bisher stockend. Ein
getakteter Test der neuen 20-Bilder/s-Version verarbeitet 80/80 synthetische
Bilder. Die reale Kamerarate dieser Version ist noch zu pruefen.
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
