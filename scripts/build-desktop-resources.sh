#!/usr/bin/env bash
# Auto-Channel: prepara desktop/resources para o pacote do desktop (F2-T03, ADR-015).
#
# Uso (na raiz do repositório; no Windows, use o Git Bash):
#   scripts/build-desktop-resources.sh            # FFmpeg do Windows (win32-x64)
#   scripts/build-desktop-resources.sh linux-x64  # outra plataforma do ffmpeg.lock
#
# 1. Baixa o FFmpeg fixado em ffmpeg.lock para desktop/resources/ffmpeg (SHA-256 conferido).
# 2. Copia LICENSE, NOTICE e THIRD_PARTY_NOTICES.md para desktop/resources/legal.
#
# As duas pastas ficam fora do git: o binário não é versionado e os textos legais
# são copiados da origem a cada build.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLATFORM="${1:-win32-x64}"
RESOURCES="$ROOT/desktop/resources"

mkdir -p "$RESOURCES"

python3 "$ROOT/scripts/fetch-ffmpeg" --dest "$RESOURCES/ffmpeg" --platform "$PLATFORM"

rm -rf "$RESOURCES/legal"
mkdir -p "$RESOURCES/legal"
for name in LICENSE NOTICE THIRD_PARTY_NOTICES.md; do
  cp "$ROOT/$name" "$RESOURCES/legal/$name"
done

echo "desktop/resources pronto (plataforma $PLATFORM):"
find "$RESOURCES/ffmpeg/bin" -type f | sort
ls "$RESOURCES/legal"
