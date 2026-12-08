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

if ! "$VENV_DIR/bin/python" -m pip --version >/dev/null 2>&1; then
    echo "pip est absent de .venv ; tentative de réparation avec ensurepip..."
    if ! "$VENV_DIR/bin/python" -m ensurepip --upgrade; then
        PYTHON_VERSION="$("$VENV_DIR/bin/python" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
        echo "Erreur : impossible d'installer pip dans .venv." >&2
        echo "Sur Ubuntu/Debian, installez le paquet correspondant :" >&2
        echo "  sudo apt install python${PYTHON_VERSION}-venv" >&2
        echo "Puis relancez ./setup_venv.sh." >&2
        exit 1
    fi
fi

"$VENV_DIR/bin/python" -m pip install --upgrade pip
"$VENV_DIR/bin/python" -m pip install -e "$PROJECT_ROOT[dev]"
"$PROJECT_ROOT/compile_translations.sh"

echo "Environnement prêt : $VENV_DIR"
