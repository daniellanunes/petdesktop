#!/usr/bin/env bash
# Gera o app do pet-desktop para macOS (PyInstaller --windowed) e o zip do release.
# Uso, a partir da raiz do projeto:  ./scripts/build_macos.sh [versao]
# Saída: dist/Pet Desktop.app, dist/pet-desktop-v<versao>-macos.zip
#        e o instalador dist/pet-desktop-v<versao>-macos.dmg (arrastar para Aplicativos)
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
# Instalador .dmg: o app e um atalho para /Applications, para arrastar e soltar.
DMG="dist/pet-desktop-v$VERSAO-macos.dmg"
PASTA_DMG="build/dmg"
rm -rf "$PASTA_DMG" "$DMG"
mkdir -p "$PASTA_DMG"
ditto "dist/Pet Desktop.app" "$PASTA_DMG/Pet Desktop.app"
ln -s /Applications "$PASTA_DMG/Aplicativos"
hdiutil create -quiet -volname "Pet Desktop $VERSAO" -srcfolder "$PASTA_DMG" \
  -fs HFS+ -format UDZO -ov "$DMG"
rm -rf "$PASTA_DMG"

echo "OK: $ZIP"
echo "OK: $DMG"
