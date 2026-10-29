#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

if [ -z "${YOLO_MODEL:-}" ] && [ -f "../models/yolov8n.pt" ]; then
  export YOLO_MODEL="../models/yolov8n.pt"
fi

. .venv/bin/activate
python -m pip install --disable-pip-version-check -r requirements.txt
if [ "${DISABLE_YOLO:-1}" = "0" ]; then
  python -m pip install --disable-pip-version-check ultralytics
fi
python video_file_receiver.py "$@"
