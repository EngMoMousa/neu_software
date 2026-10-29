#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
bash start_live_analysis.sh --source jetson-webrtc "$@"
