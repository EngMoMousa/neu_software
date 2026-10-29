#!/usr/bin/env bash
# Prefer checkout sources; the standalone /tmp starter fetches them from the Mac.
set -euo pipefail
: "${GROUND_IP:=100.89.99.65}"
: "${VIEWER_PORT:=8081}"
if ! command -v curl >/dev/null 2>&1; then
  echo "curl fehlt auf dem Jetson." >&2; exit 1
fi
python3 - <<'PY'
try:
    import gi
    gi.require_version('Gst', '1.0')
    gi.require_version('GstWebRTC', '1.0')
    gi.require_version('GstSdp', '1.0')
    from gi.repository import Gst, GstWebRTC, GstSdp
except (ImportError, ValueError) as error:
    raise SystemExit('GStreamer-Python-Bindings fehlen: '+str(error)+'\n'
                     'Benoetigt unter Ubuntu: python3-gi, gir1.2-gst-plugins-bad-1.0 und gir1.2-gstreamer-1.0.')
try:
    import websockets
except ImportError:
    raise SystemExit("Python-Modul websockets fehlt. Installieren mit:\npython3 -m pip install --user 'websockets>=9,<17'")
PY
for element in v4l2src videoconvert videoscale webrtcbin nicesrc h264parse rtph264pay; do
  if ! gst-inspect-1.0 "$element" >/dev/null 2>&1; then
    echo "GStreamer-Baustein fehlt: $element. Bitte diese Meldung weitergeben." >&2; exit 1
  fi
done
if gst-inspect-1.0 x264enc >/dev/null 2>&1; then
  encoder=x264enc
elif gst-inspect-1.0 nvv4l2h264enc >/dev/null 2>&1 && gst-inspect-1.0 nvvidconv >/dev/null 2>&1; then
  encoder=nvv4l2h264enc
else
  echo "Kein H.264-Encoder gefunden (x264enc oder nvv4l2h264enc). Bitte diese Meldung weitergeben." >&2
  exit 1
fi
script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
if [ -f "$script_dir/jetson_sender.py" ] && [ -f "$script_dir/jetson_pipeline.py" ]; then
  stream_dir="$script_dir"
  echo "Senderquellen: lokaler Projektstand in $stream_dir"
else
  stream_dir=$(mktemp -d)
  trap 'rm -rf "$stream_dir"' EXIT
  for file in jetson_sender.py jetson_pipeline.py; do
    curl -fSs --connect-timeout 10 --max-time 30 "http://$GROUND_IP:$VIEWER_PORT/$file" -o "$stream_dir/$file"
  done
  echo "Senderquellen: aktuell vom Mac geladen."
fi
echo "USB-Kamera /dev/video0: YUY2, 640x480, 30 fps; Encoder $encoder."
echo "Am Mac zuerst Empfang verbinden. Beenden mit Strg+C."
echo "Senderstand: Callback-SDP-Sicherung und Encoder-Vortest."
gst-launch-1.0 --version
stream_args=(--signaling-url "ws://$GROUND_IP:8080" --source usb-raw --raw-format YUY2
  --device /dev/video0 --width 640 --height 480 --fps 30 --bitrate-kbps 1200 --encoder "$encoder")
python3 -u "$stream_dir/jetson_sender.py" "${stream_args[@]}" --check-pipeline
python3 -u "$stream_dir/jetson_sender.py" "${stream_args[@]}"
