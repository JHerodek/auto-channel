# Gera o instalador do Windows (F2-T09): FFmpeg fixado, frontend, backend (PyInstaller) e desktop.
# Uso (na raiz do repositório): powershell -ExecutionPolicy Bypass -File scripts/build-all.ps1
# Não publica nada: o `electron-builder` roda com --publish never.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "1/5 FFmpeg fixado (ffmpeg.lock)"
python scripts/fetch-ffmpeg --dest desktop/resources/ffmpeg --platform win32-x64
if ($LASTEXITCODE -ne 0) { throw "fetch-ffmpeg falhou" }

Write-Host "2/5 Textos legais e licença do instalador"
$legal = Join-Path $root "desktop/resources/legal"
New-Item -ItemType Directory -Force -Path $legal | Out-Null
foreach ($name in @("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md")) {
  Copy-Item -Force (Join-Path $root $name) (Join-Path $legal $name)
}
Copy-Item -Force (Join-Path $root "LICENSE") (Join-Path $root "desktop/build/license.txt")

Write-Host "3/5 Frontend"
Set-Location (Join-Path $root "frontend")
pnpm build
if ($LASTEXITCODE -ne 0) { throw "build do frontend falhou" }

Write-Host "4/5 Backend empacotado"
Set-Location $root
powershell -ExecutionPolicy Bypass -File scripts/build-backend.ps1
if ($LASTEXITCODE -ne 0) { throw "build do backend falhou" }

Write-Host "5/5 Instalador NSIS"
Set-Location (Join-Path $root "desktop")
pnpm dist
if ($LASTEXITCODE -ne 0) { throw "pnpm dist falhou" }

$installer = Get-ChildItem -Path (Join-Path $root "desktop/release") -Filter "Auto-Channel-Setup-*.exe" | Select-Object -First 1
if (-not $installer) { throw "instalador não encontrado em desktop/release" }
$sizeMb = [math]::Round($installer.Length / 1MB, 1)
Write-Host "Pronto: $($installer.FullName) ($sizeMb MB)"
