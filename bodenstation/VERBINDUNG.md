# Verbindung Bodenstation <-> Jetson

**Aktueller Mac-/Jetson-Stand vom 29.10.2026:** Der Benutzer bestaetigt das
funktionierende Bild nach Rueckwechsel von Safari zum integrierten
VS-Code-Browser im eigenen Fenster. Der praktische [Startablauf](BROWSER_LIVE.md)
ist die aktuelle Bedienanleitung; [Diagnose und Abschluss](video_sandbox/LIVE_DIAGNOSE_2026-10-29.md)
dokumentieren das Safari-Problem und die Loesung im vorliegenden Aufbau.

Mac: Tailscale `100.89.99.65`; Jetson: `100.64.225.27`.
Empfangsseite `http://127.0.0.1:8081`, lokales Signaling `ws://127.0.0.1:8080`,
Jetson-Ziel `ws://100.89.99.65:8080`, lokale Liveanalyse auf 8082.
Die folgenden Windows-/allgemeinen Netzwerkhinweise bleiben als Referenz erhalten.

Diese Notiz beschreibt die Verbindung, wenn die Bodenstation auf dem Windows-Rechner laeuft und der NVIDIA Jetson in einem anderen Netz oder ueber ein eigenes Internet-Modem online ist.

Eine ausfuehrlichere technische Beschreibung von WebRTC, Signaling, GStreamer und der aktuellen LTE/Hotspot-Situation steht in [NETZWERK_UND_KOMMUNIKATION.md](NETZWERK_UND_KOMMUNIKATION.md).
Die praktische Schritt-fuer-Schritt-Anleitung fuer den naechsten Test steht in [ANLEITUNG_TAILSCALE_TEST.md](ANLEITUNG_TAILSCALE_TEST.md).

## Warum es im selben Netzwerk funktioniert hat

Die aktuelle Software nutzt WebRTC:

- `signaling_server` auf der Bodenstation: WebSocket-Signaling auf TCP-Port `8080`
- `empfaenger` auf der Bodenstation: registriert sich als `pcB`
- `sender` auf dem Jetson: registriert sich als `pcA`

Eine Adresse wie `192.168.x.x` oder `127.0.0.1` funktioniert nur lokal:

- `127.0.0.1` bedeutet immer "dieses Geraet selbst". Auf dem Jetson waere das also der Jetson, nicht die Bodenstation.
- `192.168.x.x` ist eine private LAN-Adresse und wird nicht direkt ueber das Internet geroutet.
- Mobilfunkrouter/Modems nutzen oft CGNAT. Dann kann man von aussen meistens keinen Port direkt zur Bodenstation weiterleiten.

## Empfohlene Loesung: Tailscale als Overlay-VPN

Tailscale verbindet Bodenstation und Jetson in einem privaten virtuellen Netz. Die Geraete muessen dann nicht im selben WLAN/LAN sein, bekommen aber beide eine erreichbare `100.x.y.z`-Adresse.

Vorteile:

- Kein Router-Portforwarding noetig.
- Funktioniert meistens auch hinter Mobilfunk/CGNAT.
- Der vorhandene Code kann unveraendert bleiben.

## 1. Tailscale auf der Bodenstation einrichten

PowerShell auf Windows:

```powershell
winget install Tailscale.Tailscale
& "$env:ProgramFiles\Tailscale\tailscale.exe" up
& "$env:ProgramFiles\Tailscale\tailscale.exe" ip -4
```

Die ausgegebene IP notieren, zum Beispiel:

```text
100.64.12.34
```

Diese IP wird spaeter auf dem Jetson als Ziel fuer `SIGNALING_URL` verwendet.

Falls Windows die eingehende Verbindung blockiert, PowerShell als Administrator starten und Port `8080` freigeben:

```powershell
New-NetFirewallRule -DisplayName "Bodenstation Signaling 8080" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8080
```

## 2. Tailscale auf dem Jetson einrichten

Auf dem Jetson/Linux:

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
tailscale ip -4
tailscale status
```

Verbindung zur Bodenstation testen:

```bash
ping 100.64.12.34
```

Porttest, waehrend der Signaling-Server auf der Bodenstation laeuft:

```bash
sudo apt update
sudo apt install -y netcat-openbsd
nc -vz 100.64.12.34 8080
```

`100.64.12.34` dabei durch die Tailscale-IP der Bodenstation ersetzen.

## 3. Startreihenfolge

Der Signaling-Server speichert keine alten Nachrichten. Deshalb ist die Reihenfolge wichtig:

1. Signaling-Server auf der Bodenstation starten.
2. Empfaenger auf der Bodenstation starten und in der GUI auf `Verbinden` klicken.
3. Erst danach den Jetson-Sender starten.

Wenn der Jetson-Sender zu frueh gestartet wurde, den Sender stoppen und neu starten.

## 4. Bodenstation starten

Terminal 1 auf Windows:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\signaling_server
.\start_server.ps1
```

Erwartete Ausgabe:

```text
Signaling server started: ws://0.0.0.0:8080
```

Terminal 2 auf Windows:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\empfaenger
$env:SIGNALING_URL="ws://127.0.0.1:8080"
.\start_empfaenger.ps1
```

Danach in der GUI auf `Verbinden` klicken.

Hinweis: Der Empfaenger laeuft auf derselben Maschine wie der Signaling-Server. Deshalb darf er `127.0.0.1` verwenden.

## 5. Jetson-Sender starten

Auf dem Jetson im Projektordner:

```bash
cd ~/neu_software/jetson/sender
chmod +x install_jetson.sh start_sender.sh
./install_jetson.sh
```

Sender starten:

```bash
export SIGNALING_URL=ws://100.64.12.34:8080
./start_sender.sh
```

`100.64.12.34` durch die Tailscale-IP der Bodenstation ersetzen.

Falls die Kamera nicht `/dev/video0` ist:

```bash
export SIGNALING_URL=ws://100.64.12.34:8080
export CAMERA_DEVICE=/dev/video2
./start_sender.sh
```

Falls der Jetson-Hardwareencoder nicht verfuegbar ist:

```bash
export SIGNALING_URL=ws://100.64.12.34:8080
export VIDEO_ENCODER=x264enc
./start_sender.sh
```

Falls die USB-Kamera kein MJPEG liefert:

```bash
export SIGNALING_URL=ws://100.64.12.34:8080
export VIDEO_SOURCE=usb-raw
./start_sender.sh
```

## 6. Linux-Befehle, falls die Bodenstation auf Linux laeuft

Signaling-Server:

```bash
cd ~/neu_software/bodenstation/signaling_server
chmod +x start_server.sh
./start_server.sh
```

Empfaenger:

```bash
cd ~/neu_software/bodenstation/empfaenger
chmod +x start_empfaenger.sh
export SIGNALING_URL=ws://127.0.0.1:8080
./start_empfaenger.sh
```

## 7. Fehlersuche

Signaling-Server pruefen:

```powershell
netstat -ano | findstr :8080
```

Auf dem Jetson pruefen, ob die Bodenstation erreichbar ist:

```bash
tailscale status
ping 100.64.12.34
nc -vz 100.64.12.34 8080
```

Kamera und GStreamer auf dem Jetson pruefen:

```bash
v4l2-ctl --list-devices
gst-inspect-1.0 webrtcbin
gst-inspect-1.0 nvv4l2h264enc
gst-inspect-1.0 nvvidconv
gst-inspect-1.0 x264enc
```

Typische Ursachen:

- Jetson nutzt noch `ws://127.0.0.1:8080`: falsch, das zeigt auf den Jetson selbst.
- Jetson nutzt eine `192.168.x.x`-Adresse der Bodenstation: funktioniert nur im gleichen LAN.
- Windows-Firewall blockiert TCP-Port `8080`.
- Sender wurde gestartet, bevor der Empfaenger in der GUI verbunden war. Sender neu starten.
- Signaling klappt, aber Video kommt nicht: Firewall/ICE/WebRTC pruefen; Tailscale-Verbindung und GStreamer-Logs ansehen.

## Alternative: Oeffentlicher Server mit TURN

Wenn Tailscale nicht verwendet werden soll, ist die saubere Internet-Loesung:

1. Signaling-Server auf einem oeffentlichen VPS betreiben.
2. Einen TURN-Server wie `coturn` betreiben.
3. Bodenstation und Jetson mit `wss://...` bzw. TURN konfigurieren.

Nur STUN reicht bei Mobilfunk/CGNAT oft nicht zuverlaessig. Der aktuelle Code verwendet bereits einen STUN-Server:

```text
stun://stun.l.google.com:19302
```

Fuer eine voll robuste Internet-Verbindung ohne VPN sollte der Code zusaetzlich einen TURN-Server konfigurierbar machen.
