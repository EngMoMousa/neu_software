#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
project_dir=$(cd ../.. && pwd)
bash start_field_mapping.sh --flight-dir "$project_dir/erste Flug" "$@"
