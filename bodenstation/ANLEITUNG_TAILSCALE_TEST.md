# Anleitung: Jetson und Bodenstation ueber Tailscale verbinden

Diese Anleitung ist der praktische Ablauf fuer spaetere Tests, wenn:

- die Bodenstation auf dem Laptop laeuft,
- der Laptop Internet ueber Handy-Hotspot hat,
- der Jetson an der Drohne ueber ein eigenes LTE-Modem online ist,
- kein VPS verwendet werden soll.

Der alte Signaling-Server `46.225.21.2:8080` war am 10.08.2026 nicht erreichbar. Deshalb wird der Signaling-Server lokal auf der Bodenstation gestartet und der Jetson verbindet sich ueber die Tailscale-IP des Laptops.

## Aktueller bestaetigter Stand am 29.10.2026

Livebild und Bilduebergabe funktionieren nach Benutzerbestaetigung im
integrierten VS-Code-Browser im eigenen Fenster. Der Safari-Gegenversuch ist
abgeschlossen: Daten kommen an, ein nutzbares Livebild bleibt aus. Fuer den
weiteren Betrieb den [bestaetigten Ablauf](BROWSER_LIVE.md) verwenden.
Die genaue technische Safari-Ursache und ein unterbrechungsfreier Dauerlauf
sind noch offen. Alle Befunde: [Live-Diagnose](video_sandbox/LIVE_DIAGNOSE_2026-10-29.md).

## Liveanzeige im Browser: erfolgreicher Benutzerlauf

Die C922-USB-Kamera wurde auf dem Jetson mit Rohbild YUY2, 640 × 480 und
30 fps aufgenommen und lokal mit `ximagesink` angezeigt. Der Benutzer bestaetigt
nach dem Start des aktualisierten Senderordners mit `bash start_browser_stream.sh`
auch die Uebertragung des Kamerabilds auf den Mac. Der Browser-Empfaenger ist
unter `http://127.0.0.1:8081` erreichbar.
Start und aktueller Nachweis: [USB-Kamera im Mac-Browser](BROWSER_LIVE.md).
Die [klassische Liveanalyse mit Pixelkarte](LIVE_ANALYSE.md) erhaelt bereits
reale Browserbilder. Ein kurzer Kontrollstand dokumentiert 45 angenommene
und 44 verarbeitete Bilder bei einem ersetzten Zwischenbild. Noch offen sind
Zielerkennung am realen Versuchsobjekt, Gesamtlatenz, Dauerbildrate und
Wiederanlauf nach systematisch herbeigefuehrten Netzwerkunterbrechungen.

## Arbeitsstand am 29.10.2026: Beide Geraete im selben Tailnet

- Mac: `macbook-pro-von-mo`, Tailscale-IP `100.89.99.65`.
- Jetson: `mb-desktop`, Tailscale-IP `100.64.225.27`.
- Beide Geraete wurden in der Tailscale-App online angezeigt.
- Vom Benutzer auf dem Mac ausgefuehrt: `ping -c 4 100.64.225.27`;
  vier Antworten, 0 % Paketverlust, RTT 42,164 bis 682,234 ms.
  Die IP-Verbindung ist damit belegt; Livevideo wurde dadurch noch nicht getestet.
- Beim Serverstart fehlten Node.js und npm auf dem Mac. Node.js 22.23.4 mit
  npm 10.9.9 wurde aus dem offiziellen, SHA-256-geprueften macOS-Intel-Archiv
  im Benutzerordner installiert. `~/.local/bin` wird ueber `~/.zprofile`
  zum Suchpfad hinzugefuegt; das Serverstartskript erkennt diesen Pfad auch
  in bereits geoeffneten Terminals.
- `npm ci` und der Signaling-Integrationstest (`npm test`, SDP/ICE-Weiterleitung,
  ungueltige Nachrichten und Wiederverbindung) sind auf diesem Mac bestanden.
- Signaling-Server gestartet: `ws://0.0.0.0:8080`. Lokale TCP-Pruefungen auf
  `127.0.0.1:8080` und `100.89.99.65:8080` sind erfolgreich.
- Vom Benutzer auf dem Jetson ausgefuehrt:
  `nc -vz 100.89.99.65 8080` meldet `succeeded`.
  Der Signaling-Port ist somit ueber Tailscale vom Jetson erreichbar.
- Ein erneuter Mac-Serverstart meldet erwartungsgemaess einen belegten Port;
  der bestehende Node-Prozess lauscht bereits auf TCP 8080 und wird weiterverwendet.
- Der native Qt-WebRTC-Empfaenger ist auf diesem Mac weiterhin nicht
  eingerichtet. In der geprueften System-Python-Umgebung fehlen `gi`, PySide6,
  OpenCV und websockets; `gst-launch-1.0` sowie eine Empfaenger-`.venv` sind
  nicht vorhanden. Die getrennte Video-Sandbox ersetzt diese WebRTC-Abhaengigkeiten
  nicht. Der bestaetigte Livevideonachweis verwendet den zusaetzlichen
  Browser-Empfaenger und benoetigt diese nativen Mac-Abhaengigkeiten nicht.

## Historischer Arbeitsstand am 15.10.2026: Mac eingerichtet, Jetson noch nicht verfuegbar

- Tailscale ist auf dem Mac installiert und erfolgreich angemeldet.
- Laut Screenshot ist `macbook-pro-von-mo` online, Tailscale-IP: `100.89.99.65`.
- Der Mac ist im Tailnet des verwendeten GitHub-Kontos angemeldet.
- Der Jetson ist aktuell nicht vor Ort/verfuegbar. Seine Einrichtung ist noch offen.
- Noch nicht nachgewiesen: Verbindung Mac <-> Jetson, Porttest 8080 und Livevideo ueber Tailscale.
- Auch der WebRTC-Empfaenger auf macOS ist noch nicht als lauffaehig bestaetigt;
  Python, Qt, GStreamer/PyGObject und die benoetigten Plugins muessen geprueft werden.

### Beim naechsten Oeffnen mit Codex

An Codex schreiben:

> Lies den Arbeitsstand in bodenstation/ANLEITUNG_TAILSCALE_TEST.md.
> Tailscale ist auf meinem Mac eingerichtet (zuletzt 100.89.99.65).
> Pruefe mit mir die Voraussetzungen auf dem Mac. Sobald der Jetson verfuegbar ist,
> richten wir dort Tailscale ein und testen erst die Netzwerkverbindung, dann WebRTC.

Solange der Jetson fehlt: Mac-Abhaengigkeiten und lokalen Signaling-Server pruefen.
Ein erfolgreicher lokaler Test ersetzt noch keinen Jetson-/Mobilfunktest.

### Sobald der Jetson verfuegbar ist

1. Mac mit Internet verbinden und Tailscale einschalten. Die aktuelle Mac-IP
   in der Tailscale-App bestaetigen; unten gegebenenfalls ersetzen.
2. Auf dem Jetson (Linux mit Internet) installieren und anmelden:

   ```bash
   curl -fsSL https://tailscale.com/install.sh | sh
   sudo tailscale up
   ```

   Den angezeigten Link auf dem Mac oeffnen und dasselbe Konto verwenden.
3. Auf dem Jetson pruefen:

   ```bash
   tailscale status
   tailscale ping 100.89.99.65
   ```

   Beide Geraete muessen im selben Tailnet sichtbar sein. Erst bei erfolgreichem
   Verbindungstest fortfahren.
4. Auf dem Mac aus dem Projektordner den Signaling-Server starten:

   ```bash
   cd bodenstation/signaling_server
   bash start_server.sh
   ```

5. Auf dem Jetson den laufenden Server testen:

   ```bash
   nc -vz 100.89.99.65 8080
   ```

   Bei Fehlern Tailscale-Zugriffsregeln, Server und macOS-Firewall pruefen.
6. In einem zweiten Mac-Terminal aus dem Projektordner den Empfaenger starten:

   ```bash
   cd bodenstation/empfaenger
   export SIGNALING_URL=ws://127.0.0.1:8080
   bash start_empfaenger.sh
   ```

   In der GUI `Verbinden` klicken. Bei fehlendem `gi`/GStreamer zuerst die
   macOS-Abhaengigkeiten beheben.
7. Auf dem Jetson im dortigen Projektordner starten:

   ```bash
   cd jetson/sender
   export SIGNALING_URL=ws://100.89.99.65:8080
   bash start_sender.sh
   ```

8. Ergebnis dokumentieren: Verbindungsweg (direkt/Relay), Livebild, Verzoegerung,
   Aussetzer und Verhalten nach Verbindungsabbruch. Ein erreichbarer Signaling-Port
   allein bestaetigt noch keine funktionierende WebRTC-Videoverbindung.

Die folgenden Abschnitte enthalten die bisherige Anleitung fuer eine
Windows-Bodenstation. Fuer den aktuellen Mac gelten die Schritte oben.

## 1. Tailscale auf dem Laptop installieren

Windows:

```powershell
winget install Tailscale.Tailscale
```

Danach Tailscale starten und einloggen. Falls der Befehl `winget` nicht funktioniert, Tailscale manuell herunterladen:

```text
https://tailscale.com/download/windows
```

Tailscale-IP des Laptops anzeigen:

```powershell
& "$env:ProgramFiles\Tailscale\tailscale.exe" ip -4
```

Beispiel:

```text
100.80.12.34
```

Diese IP spaeter auf dem Jetson fuer `SIGNALING_URL` verwenden.

## 2. Windows-Firewall fuer Port 8080 freigeben

PowerShell als Administrator:

```powershell
New-NetFirewallRule -DisplayName "Bodenstation Signaling 8080" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8080
```

## 3. Tailscale auf dem Jetson installieren

Auf dem Jetson:

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
tailscale status
tailscale ip -4
```

Beim ersten Start zeigt `sudo tailscale up` einen Login-Link. Diesen im Browser oeffnen und mit demselben Tailscale-Konto anmelden.

## 4. Verbindung Laptop <-> Jetson testen

Auf dem Jetson:

```bash
ping 100.80.12.34
```

`100.80.12.34` durch die Tailscale-IP des Laptops ersetzen.

## 5. Bodenstation starten

Terminal 1 auf dem Laptop:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\signaling_server
.\start_server.ps1
```

Erwartete Ausgabe:

```text
Signaling server started: ws://0.0.0.0:8080
```

Terminal 2 auf dem Laptop:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\empfaenger
$env:SIGNALING_URL="ws://127.0.0.1:8080"
.\start_empfaenger.ps1
```

Danach in der GUI auf `Verbinden` klicken.

## 6. Port 8080 vom Jetson testen

Waehrend der Signaling-Server auf dem Laptop laeuft, auf dem Jetson:

```bash
nc -vz 100.80.12.34 8080
```

Falls `nc` fehlt:

```bash
sudo apt update
sudo apt install -y netcat-openbsd
```

Erwartung:

```text
succeeded
```

Wenn der Test fehlschlaegt, sind Tailscale, Firewall oder die Laptop-IP noch nicht korrekt.

## 7. Jetson-Sender starten

Auf dem Jetson:

```bash
cd ~/neu_software/jetson/sender
export SIGNALING_URL=ws://100.80.12.34:8080
./start_sender.sh
```

`100.80.12.34` durch die Tailscale-IP des Laptops ersetzen.

## 8. Startreihenfolge

Die Reihenfolge ist wichtig:

1. Tailscale auf beiden Geraeten online.
2. Signaling-Server auf der Bodenstation starten.
3. Empfaenger-GUI starten und `Verbinden` klicken.
4. Jetson-Sender starten.

Wenn der Jetson-Sender vor dem Empfaenger gestartet wurde, den Jetson-Sender stoppen und neu starten.

## 9. Kamera-/Encoder-Fallbacks auf dem Jetson

Falls die Kamera nicht `/dev/video0` ist:

```bash
export SIGNALING_URL=ws://100.80.12.34:8080
export CAMERA_DEVICE=/dev/video2
./start_sender.sh
```

Falls der NVIDIA-Hardwareencoder nicht funktioniert:

```bash
export SIGNALING_URL=ws://100.80.12.34:8080
export VIDEO_ENCODER=x264enc
./start_sender.sh
```

Falls die USB-Kamera kein MJPEG liefert:

```bash
export SIGNALING_URL=ws://100.80.12.34:8080
export VIDEO_SOURCE=usb-raw
./start_sender.sh
```

## 10. Fehlersuche

Auf dem Laptop pruefen, ob der Server auf Port `8080` laeuft:

```powershell
netstat -ano | findstr :8080
```

Auf dem Jetson pruefen:

```bash
tailscale status
ping 100.80.12.34
nc -vz 100.80.12.34 8080
```

Kamera und GStreamer pruefen:

```bash
v4l2-ctl --list-devices
gst-inspect-1.0 webrtcbin
gst-inspect-1.0 nvv4l2h264enc
gst-inspect-1.0 nvvidconv
gst-inspect-1.0 x264enc
```

Typische Fehler:

- `SIGNALING_URL=ws://127.0.0.1:8080` auf dem Jetson ist falsch. Das zeigt auf den Jetson selbst.
- Eine `192.168.x.y`-IP funktioniert nur, wenn Jetson und Laptop im selben lokalen Netz sind.
- Windows-Firewall blockiert Port `8080`.
- Empfaenger war noch nicht verbunden, als der Sender gestartet wurde.
- Tailscale ist auf einem der beiden Geraete nicht eingeloggt oder nicht online.

## Quellen

- Windows-Installation: https://tailscale.com/docs/install/windows
- Linux-Installation: https://tailscale.com/docs/install/linux
- Tailscale Personal Plan: https://tailscale.com/pricing
