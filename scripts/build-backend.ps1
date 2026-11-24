# Gera o backend empacotado (PyInstaller, modo onedir) em backend/dist/autochannel-server/.
# Uso (na raiz do repositório): powershell -ExecutionPolicy Bypass -File scripts/build-backend.ps1
# Programas nativos não respeitam $ErrorActionPreference: cada comando checa o próprio código de saída.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\backend")

uv sync --frozen
if ($LASTEXITCODE -ne 0) { Write-Error "uv sync falhou"; exit 1 }

uv run pyinstaller packaging/autochannel.spec --noconfirm
if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller falhou"; exit 1 }

uv run python packaging/smoke.py
if ($LASTEXITCODE -ne 0) { Write-Error "teste de fumaça do backend empacotado falhou"; exit 1 }
