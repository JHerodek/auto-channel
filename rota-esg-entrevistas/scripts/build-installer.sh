#!/usr/bin/env bash
# Gera o instalador Windows (.exe) a partir de dist/win-unpacked.
# Usa o makensis nativo baixado pelo electron-builder, então não precisa de Wine.
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="$(node -p "require('./package.json').version")"
SRC="dist/win-unpacked"
OUT="dist/Rota-ESG-Entrevistas-Setup-${VERSION}.exe"

if [ ! -f "$SRC/Rota ESG Entrevistas.exe" ]; then
  echo "Falta $SRC. Rode antes: npx electron-builder --win --dir" >&2
  exit 1
fi

NSIS_ROOT="$(find "${ELECTRON_BUILDER_CACHE:-$HOME/.cache/electron-builder}" -maxdepth 2 -type d -name 'nsis-3*' ! -name 'nsis-resources*' | sort | tail -1)"
if [ -z "$NSIS_ROOT" ]; then
  echo "NSIS não encontrado no cache do electron-builder. Rode 'npx electron-builder --win' uma vez para baixá-lo." >&2
  exit 1
fi
case "$(uname -s)" in
  Darwin) MAKENSIS="$NSIS_ROOT/mac/makensis" ;;
  *) MAKENSIS="$NSIS_ROOT/linux/makensis" ;;
esac

NSISDIR="$NSIS_ROOT" "$MAKENSIS" -V2 \
  -DSRCDIR="$PWD/$SRC" -DOUTFILE="$PWD/$OUT" -DVERSION="$VERSION" \
  build/installer.nsi

echo "Instalador: $OUT"
