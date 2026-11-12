# Jetson Sender

## Kamera-Sender automatisch beim Einschalten starten

Neu: [Autostart mit automatischem Wiederanlauf](AUTOSTART.md).
Den aktualisierten Senderordner auf den Jetson kopieren und dort einmal
`bash install_autostart.sh` ausführen. Danach Jetson einschalten und die
Bodenstation auf dem Mac starten; kein manueller Senderbefehl nötig.
Die Installation/der Neustarttest am Gerät stehen noch aus.

## Direkte Analyse auf dem Mac ohne Browser

Der vorhandene aktuelle Sender kann den neuen direkten Mac-Empfaenger
adressieren: im Senderordner
`RECEIVER_ID=pcB-direct bash start_browser_stream.sh` starten. Vorher auf dem
Mac Signaling und `start_jetson_analysis.sh` starten. Anleitung und
bestätigter Hardwaretest: [Jetson direkt](../bodenstation/JETSON_DIREKT.md).

## Bestaetigter aktueller Start auf dem vorhandenen Jetson

Am 29.10.2026 bestaetigt der Benutzer das funktionierende Livebild nach dem
Wechsel von Safari zum integrierten VS-Code-Browser auf dem Mac. Der gepruefte
Start erfolgt im Ordner `~/Desktop/jetson/sender`:

```bash
bash start_browser_stream.sh
```

Dieser Browserstart verwendet die C922 mit `/dev/video0`, YUY2, 640 × 480,
30 fps und bevorzugt `x264enc` mit 1200 kbit/s. Er benoetigt kein `jpegdec`,
das auf dem vorhandenen Jetson fehlt. Mac-Empfang zuerst verbinden, danach
Sender starten. Die allgemeine MJPEG-/Hardwareencoder-Konfiguration weiter
unten ist eine andere Startvariante.

Vollstaendige Startreihenfolge und Fehlerhilfe:
[Browser-Liveempfang](../bodenstation/BROWSER_LIVE.md).
Befunde und Erfolgsmeldung: [Live-Diagnose](../bodenstation/video_sandbox/LIVE_DIAGNOSE_2026-10-29.md).

Dieser Ordner gehoert auf das NVIDIA Jetson Orin Nano Super Dev Kit.

Der Sender nutzt standardmaessig die aus dem Jetson-Ordner uebernommene funktionierende Pipeline:

```text
USB-Kamera MJPEG -> jpegdec -> nvvidconv -> nvv4l2h264enc -> WebRTC
```

Das ist fuer den Jetson besser als reine CPU-Kodierung mit `x264enc`.

## Installation

```bash
chmod +x install_jetson.sh start_sender.sh
./install_jetson.sh
```

## Start mit USB-Kamera

IP-Adresse der Bodenstation einsetzen:

```bash
export SIGNALING_URL=ws://192.168.1.50:8080
./start_sender.sh
```

Standardwerte:

```bash
CAMERA_DEVICE=/dev/video0
VIDEO_SOURCE=usb-mjpeg
VIDEO_ENCODER=nvv4l2h264enc
VIDEO_WIDTH=1280
VIDEO_HEIGHT=720
VIDEO_FPS=30
BITRATE_KBPS=4000
```

Falls die Kamera nicht `/dev/video0` ist:

```bash
export SIGNALING_URL=ws://192.168.1.50:8080
export CAMERA_DEVICE=/dev/video2
./start_sender.sh
```

## Fallback ohne Hardwareencoder

Wenn `nvv4l2h264enc` nicht verfuegbar ist:

```bash
export SIGNALING_URL=ws://192.168.1.50:8080
export VIDEO_ENCODER=x264enc
./start_sender.sh
```

Wenn die USB-Kamera kein MJPEG liefert:

```bash
export SIGNALING_URL=ws://192.168.1.50:8080
export VIDEO_SOURCE=usb-raw
./start_sender.sh
```

## Start mit CSI-Kamera

```bash
export SIGNALING_URL=ws://192.168.1.50:8080
python3 jetson_sender.py --source csi --encoder nvv4l2h264enc --width 1280 --height 720 --fps 30 --bitrate-kbps 4000
```

## Kamera und Plugins pruefen

```bash
v4l2-ctl --list-devices
gst-inspect-1.0 webrtcbin
gst-inspect-1.0 nvv4l2h264enc
gst-inspect-1.0 nvvidconv
gst-inspect-1.0 x264enc
```

## Optional: DJI-Telemetrie

Der Ordner `telemetry_bridge` enthaelt die aus dem Jetson-Backup gefundene DJI-OSDK-Bridge fuer Batteriedaten. Sie ist nicht noetig fuer die Videoverbindung.
