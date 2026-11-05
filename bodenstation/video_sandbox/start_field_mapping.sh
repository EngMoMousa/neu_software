#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
bash start_jetson_analysis.sh --field-mapping "$@"
