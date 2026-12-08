#!/usr/bin/env bash

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJECT_ROOT/.venv"

cd "$PROJECT_ROOT"

PYTHON=""
for candidate in python3.12 python3; do
    if command -v "$candidate" >/dev/null 2>&1 &&
        "$candidate" -c 'import sys; raise SystemExit(sys.version_info < (3, 12))' 2>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done

if [[ -z "$PYTHON" ]]; then
    echo "Erreur : Python 3.12 ou plus récent est requis." >&2
    exit 1
fi

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
    echo "Création de l'environnement virtuel dans $VENV_DIR..."
    "$PYTHON" -m venv "$VENV_DIR"
else
    if ! "$VENV_DIR/bin/python" -c 'import sys; raise SystemExit(sys.version_info < (3, 12))'; then
        echo "Erreur : .venv utilise une version de Python antérieure à 3.12." >&2
        echo "Supprimez .venv puis relancez ce script." >&2
        exit 1
    fi
    echo "Environnement virtuel existant : $VENV_DIR"
fi

"$VENV_DIR/bin/python" -m pip install --upgrade pip
"$VENV_DIR/bin/python" -m pip install -e "$PROJECT_ROOT[dev]"
"$PROJECT_ROOT/compile_translations.sh"

echo "Environnement prêt : $VENV_DIR"
