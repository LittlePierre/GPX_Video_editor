#!/usr/bin/env bash

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$PROJECT_ROOT/.venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
    echo "Erreur : .venv est absent ; exécutez ./setup_venv.sh avant de compiler les traductions." >&2
    exit 1
fi

"$PYTHON" "$PROJECT_ROOT/compile_translations.py"
