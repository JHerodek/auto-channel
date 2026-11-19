#!/usr/bin/env sh
# Gera o backend empacotado (PyInstaller, modo onedir) em backend/dist/autochannel-server/.
set -eu
cd "$(dirname "$0")/../backend"
uv sync --frozen
uv run pyinstaller packaging/autochannel.spec --noconfirm
uv run python packaging/smoke.py
