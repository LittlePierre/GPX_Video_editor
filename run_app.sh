#!/usr/bin/env bash

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJECT_ROOT/.venv"

cd "$PROJECT_ROOT"

if [[ ! -x "$VENV_DIR/bin/gpx-video-editor" ]]; then
    echo "L'application n'est pas encore installée ; initialisation de .venv..."
    "$PROJECT_ROOT/setup_venv.sh"
fi

exec "$VENV_DIR/bin/gpx-video-editor" "$@"
