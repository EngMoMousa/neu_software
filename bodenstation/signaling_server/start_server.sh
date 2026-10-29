#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

# Also work in terminals opened before a user-local Node.js installation.
if ! command -v npm >/dev/null 2>&1 && [ -x "$HOME/.local/bin/npm" ] && [ -x "$HOME/.local/bin/node" ]; then
  export PATH="$HOME/.local/bin:$PATH"
fi

if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "Node.js und npm fehlen. Eine unterstuetzte Node.js-LTS-Version installieren: https://nodejs.org/en/download" >&2
  exit 127
fi

if [ ! -d "node_modules" ]; then
  npm ci
fi

npm start
