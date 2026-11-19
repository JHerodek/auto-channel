# Gera o backend empacotado (PyInstaller, modo onedir) em backend/dist/autochannel-server/.
# Uso (na raiz do repositório): powershell -ExecutionPolicy Bypass -File scripts/build-backend.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\backend")
uv sync --frozen
uv run pyinstaller packaging/autochannel.spec --noconfirm
uv run python packaging/smoke.py
