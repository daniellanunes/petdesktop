#!/usr/bin/env bash
# Abre o pet-desktop em modo dev no macOS: cria a .venv (se preciso), instala as
# dependências e roda `python -m pet_desktop --dev`.
# Uso, a partir de qualquer pasta:  ./scripts/run_dev.sh
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install --quiet -r requirements.txt
PYTHONPATH=src exec .venv/bin/python -m pet_desktop --dev "$@"
