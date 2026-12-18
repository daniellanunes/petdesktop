#!/usr/bin/env bash
# Gera o app do pet-desktop para macOS (PyInstaller --windowed) e o zip do release.
# Uso, a partir da raiz do projeto:  ./scripts/build_macos.sh [versao]
# Saída: dist/Pet Desktop.app  e  dist/pet-desktop-v<versao>-macos.zip
set -euo pipefail
VERSAO="${1:-1.1.0}"
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"
[ -x .venv/bin/python ] || { echo "Crie a .venv antes (scripts/run_dev.sh faz isso)."; exit 1; }

.venv/bin/python -m pip install --quiet -r requirements.txt pyinstaller

.venv/bin/python -m PyInstaller --noconfirm --clean --windowed \
  --name "Pet Desktop" \
  --osx-bundle-identifier io.github.daniellanunes.petdesktop \
  --paths src \
  --add-data "assets:assets" \
  --exclude-module pytest \
  src/pet_desktop/__main__.py

PLIST="dist/Pet Desktop.app/Contents/Info.plist"
# Sem ícone no Dock (o controle fica na barra de menus) e versão no Finder.
/usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" "$PLIST" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Set :LSUIElement true" "$PLIST"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSAO" "$PLIST"
# O Info.plist mudou depois da assinatura ad-hoc do PyInstaller: assina de novo.
codesign --force --deep --sign - "dist/Pet Desktop.app"

ZIP="dist/pet-desktop-v$VERSAO-macos.zip"
rm -f "$ZIP"
ditto -c -k --keepParent "dist/Pet Desktop.app" "$ZIP"
echo "OK: $ZIP"
