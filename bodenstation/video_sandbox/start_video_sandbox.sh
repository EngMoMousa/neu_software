#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ -z "${VIDEO_FILE:-}" ]; then
  echo "Setze zuerst VIDEO_FILE, z.B.: export VIDEO_FILE=/pfad/zum/drohnenvideo.mp4" >&2
  exit 1
fi

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

if [ -z "${YOLO_MODEL:-}" ] && [ -f "../models/yolov8n.pt" ]; then
  export YOLO_MODEL="../models/yolov8n.pt"
fi

. .venv/bin/activate
python -m pip install --disable-pip-version-check PySide6 opencv-python ultralytics numpy
python video_file_receiver.py
