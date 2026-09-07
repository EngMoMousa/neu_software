# Lokale Sandbox ohne Jetson

Diese Sandbox ist fuer die Entwicklung ohne Jetson gedacht. Ziel ist, die echte Bodenstation weiterzuverwenden und den Jetson vorerst durch Dummy-Prozesse zu ersetzen.

## Was getestet werden kann

Es gibt zwei Stufen:

1. `dummy_signaling_client.py`: testet nur WebSocket-Signaling und Registrierung als `pcA`.
2. `dummy_webrtc_sender.py`: sendet ein GStreamer-Testbild per WebRTC an den echten Empfaenger.
3. `dummy_webrtc_sender.py --source file`: sendet eine Videodatei wie eine Kameraquelle.

Der echte Ablauf bleibt gleich:

```text
Signaling-Server -> Empfaenger pcB -> Sender pcA
```

Spaeter wird der Dummy-Sender durch den echten Jetson-Sender ersetzt.

## Startreihenfolge

Terminal 1:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\signaling_server
.\start_server.ps1
```

Terminal 2:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\empfaenger
$env:SIGNALING_URL="ws://127.0.0.1:8080"
.\start_empfaenger.ps1
```

In der GUI auf `Verbinden` klicken.

## Stufe 1: Signaling testen

Terminal 3:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\sandbox
.\start_dummy_signaling.ps1
```

Dieser Dummy sendet absichtlich kein WebRTC-Angebot. Er prueft nur, ob:

- der Signaling-Server laeuft,
- sich ein Sender als `pcA` registrieren kann,
- Nachrichten an `pcB` weitergeleitet werden.

## Stufe 2: WebRTC-Testbild senden

Terminal 3:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\sandbox
.\start_dummy_webrtc.ps1
```

Der Dummy verwendet:

```text
videotestsrc -> x264enc -> rtph264pay -> webrtcbin
```

Damit wird die WebRTC-Pipeline ohne Kamera und ohne Jetson getestet.

## Stufe 3: Drohnenvideo als Kameraersatz senden

Wenn ein fertiges Drohnenvideo vorliegt, kann es als Quelle benutzt werden. Dadurch arbeitet die Bodenstation so, als kaeme das Bild live vom Jetson.

Terminal 3:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\sandbox
$env:VIDEO_FILE="C:\Pfad\zum\drohnenvideo.mp4"
.\start_video_file_webrtc.ps1
```

Alternativ direkt ueber den Dummy-Sender:

```powershell
$env:DUMMY_SOURCE="file"
$env:VIDEO_FILE="C:\Pfad\zum\drohnenvideo.mp4"
.\start_dummy_webrtc.ps1
```

Die Pipeline fuer Videodateien ist:

```text
uridecodebin -> videoconvert -> videoscale -> videorate -> x264enc -> rtph264pay -> webrtcbin
```

Standardmaessig wird das Video am Ende wieder von vorne gestartet. Das simuliert eine fortlaufende Kameraquelle. Zum einmaligen Abspielen:

```powershell
.\.venv\Scripts\python.exe .\dummy_webrtc_sender.py --source file --video-file "C:\Pfad\zum\drohnenvideo.mp4" --no-loop
```

## Dynamische Parameter

Die Dummy-Pipeline kann ueber Umgebungsvariablen angepasst werden:

```powershell
$env:SIGNALING_URL="ws://127.0.0.1:8080"
$env:VIDEO_WIDTH="1280"
$env:VIDEO_HEIGHT="720"
$env:VIDEO_FPS="30"
$env:BITRATE_KBPS="2500"
$env:DUMMY_PATTERN="ball"
$env:VIDEO_ENCODER="x264enc"
.\start_dummy_webrtc.ps1
```

Fuer eine Videodatei:

```powershell
$env:DUMMY_SOURCE="file"
$env:VIDEO_FILE="C:\Pfad\zum\drohnenvideo.mp4"
$env:VIDEO_WIDTH="1280"
$env:VIDEO_HEIGHT="720"
$env:VIDEO_FPS="30"
$env:BITRATE_KBPS="2500"
.\start_dummy_webrtc.ps1
```

Direkt per Python:

```powershell
.\.venv\Scripts\python.exe .\dummy_webrtc_sender.py --width 640 --height 360 --fps 15 --bitrate-kbps 1000 --pattern smpte
```

## Linux-Befehle

```bash
cd ~/neu_software/bodenstation/sandbox
chmod +x start_dummy_signaling.sh start_dummy_webrtc.sh
./start_dummy_signaling.sh
```

Oder:

```bash
./start_dummy_webrtc.sh
```

Videodatei unter Linux:

```bash
export VIDEO_FILE=/pfad/zum/drohnenvideo.mp4
./start_video_file_webrtc.sh
```

## Spaeterer Wechsel zum echten Jetson

Wenn der Jetson verfuegbar ist, bleibt die Bodenstation gleich. Nur Terminal 3 wird ersetzt:

Dummy:

```powershell
cd C:\Users\mohmo\Documents\FH\projektarbeit\neu_software\bodenstation\sandbox
.\start_dummy_webrtc.ps1
```

Echter Jetson:

```bash
cd ~/neu_software/jetson/sender
export SIGNALING_URL=ws://IP_DER_BODENSTATION:8080
./start_sender.sh
```

Bei Tailscale ist `IP_DER_BODENSTATION` die Tailscale-IP des Laptops.

## Typische Fehler

- `dummy_signaling_client.py` prueft nur Signaling, nicht Video.
- `dummy_webrtc_sender.py` braucht GStreamer/PyGObject wie der echte Empfaenger.
- Fuer Videodateien braucht GStreamer passende Demuxer/Decoder fuer das Dateiformat.
- Der Empfaenger muss zuerst verbunden sein, sonst verwirft der Signaling-Server das erste Offer.
- Wenn `x264enc` fehlt, pruefen:

```bash
gst-inspect-1.0 x264enc
gst-inspect-1.0 openh264enc
```

Dann alternativ:

```powershell
$env:VIDEO_ENCODER="openh264enc"
.\start_dummy_webrtc.ps1
```
