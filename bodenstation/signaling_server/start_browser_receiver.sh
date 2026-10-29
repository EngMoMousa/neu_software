#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if ! command -v node >/dev/null 2>&1 && [ -x "$HOME/.local/bin/node" ]; then
  export PATH="$HOME/.local/bin:$PATH"
fi
if ! command -v node >/dev/null 2>&1; then
  echo "Node.js fehlt. Bitte Node.js LTS installieren." >&2
  exit 127
fi
node browser_receiver_server.js
