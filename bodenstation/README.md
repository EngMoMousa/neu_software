# Bodenstation

Die Bodenstation besteht aus drei Teilen:

- `signaling_server`: Node.js WebSocket-Server fuer WebRTC-Signaling
- `empfaenger`: Python/Qt/GStreamer-Empfaenger mit Livebild und optionaler YOLO-Erkennung
- `android`: Eigenstaendige Android-Tablet-App (Kotlin, integrierter Signaling-Server Port 8080, direkter WebRTC-Empfang, OpenCV-Farbzielerkennung, Live-Feldkarte mit Ursprung `(0,0)` und Flugarchiv) — Anleitung: [android/README.md](android/README.md)

## 1. Signaling-Server starten

```powershell
cd signaling_server
.\start_server.ps1
```

Erwartete Ausgabe:

```text
Signaling server started: ws://0.0.0.0:8080
```

## 2. Empfaenger starten

In einem zweiten Terminal:

```powershell
cd empfaenger
.\start_empfaenger.ps1
```

Dann in der GUI auf `Verbinden` klicken.

## Konfiguration

Die Datei `empfaenger/connection_config.json` enthaelt die Verbindungskonfiguration.

Wenn der Signaling-Server auf derselben Bodenstation laeuft, kann diese Einstellung bleiben:

```json
"signaling_url": "ws://127.0.0.1:8080"
```

Der Jetson muss dagegen die echte IP-Adresse der Bodenstation verwenden, zum Beispiel:

```bash
export SIGNALING_URL=ws://192.168.1.50:8080
```

Wenn Bodenstation und Jetson nicht im selben Netzwerk sind, siehe [VERBINDUNG.md](VERBINDUNG.md).
Eine technische Einordnung von WebRTC, Signaling, GStreamer und der aktuellen LTE/Hotspot-Situation steht in [NETZWERK_UND_KOMMUNIKATION.md](NETZWERK_UND_KOMMUNIKATION.md).
Die praktische Schritt-fuer-Schritt-Anleitung fuer den naechsten Test steht in [ANLEITUNG_TAILSCALE_TEST.md](ANLEITUNG_TAILSCALE_TEST.md).
Die lokale Entwicklungs-Sandbox ohne Jetson steht in [SANDBOX.md](SANDBOX.md).
Falls der Windows-Empfaenger wegen fehlendem `gi` nicht startet, kann mit fertigen Drohnenvideos in [VIDEO_SANDBOX.md](VIDEO_SANDBOX.md) weitergearbeitet werden.
Der ausgearbeitete Stand des Teilthemas Kartierung steht in [doku/KARTIERUNG.md](doku/KARTIERUNG.md), inklusive Bildern je Verarbeitungsstufe und Messwerten.

## YOLO

Der Empfaenger sucht standardmaessig nach:

```text
runs/detect/train/weights/best.pt
```

Wenn diese Datei fehlt, startet die GUI trotzdem und zeigt das Livebild ohne Objekterkennung.
