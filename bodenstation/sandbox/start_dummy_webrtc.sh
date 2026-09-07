#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  python3 -m venv .venv --system-site-packages
fi

. .venv/bin/activate
python -m pip install --disable-pip-version-check websockets
python dummy_webrtc_sender.py
