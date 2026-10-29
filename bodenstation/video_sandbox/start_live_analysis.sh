#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
if ! .venv/bin/python -c 'import cv2, numpy, PySide6' >/dev/null 2>&1; then
  .venv/bin/python -m pip install -r requirements.txt
fi
direct_jetson=false
for argument in "$@"; do
  if [[ "$argument" == "jetson-webrtc" || "$argument" == "--source=jetson-webrtc" ]]; then direct_jetson=true; fi
done
if $direct_jetson && ! .venv/bin/python -c 'from importlib.metadata import version; assert version("aiortc") == "1.13.0"; assert version("websockets") == "15.0.1"' >/dev/null 2>&1; then
  .venv/bin/python -m pip install --only-binary=:all: -r requirements_jetson_receiver.txt
fi
.venv/bin/python run_live_analysis.py "$@"
