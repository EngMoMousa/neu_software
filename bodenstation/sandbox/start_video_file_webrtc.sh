#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ -z "${VIDEO_FILE:-}" ]; then
  echo "Setze zuerst VIDEO_FILE, z.B.: export VIDEO_FILE=/pfad/zum/drohnenvideo.mp4" >&2
  exit 1
fi

export DUMMY_SOURCE=file
./start_dummy_webrtc.sh
