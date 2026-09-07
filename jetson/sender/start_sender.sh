#!/usr/bin/env bash
set -euo pipefail

: "${SIGNALING_URL:=ws://127.0.0.1:8080}"
: "${CAMERA_DEVICE:=/dev/video0}"
: "${VIDEO_WIDTH:=1280}"
: "${VIDEO_HEIGHT:=720}"
: "${VIDEO_FPS:=30}"
: "${BITRATE_KBPS:=4000}"
: "${VIDEO_SOURCE:=usb-mjpeg}"
: "${VIDEO_ENCODER:=nvv4l2h264enc}"

python3 jetson_sender.py \
  --signaling-url "$SIGNALING_URL" \
  --device "$CAMERA_DEVICE" \
  --width "$VIDEO_WIDTH" \
  --height "$VIDEO_HEIGHT" \
  --fps "$VIDEO_FPS" \
  --bitrate-kbps "$BITRATE_KBPS" \
  --source "$VIDEO_SOURCE" \
  --encoder "$VIDEO_ENCODER"
