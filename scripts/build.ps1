# Gera o executável do pet-desktop (PyInstaller --onedir) e o zip para o release.
# Uso, a partir da raiz do projeto:
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build.ps1 [-Versao 1.0.0]
# Saída: dist\pet-desktop\pet-desktop.exe  e  dist\pet-desktop-v<versao>-windows.zip
# Este arquivo usa só ASCII porque o PowerShell 5.1 lê .ps1 sem BOM como ANSI.

[CmdletBinding()]
param(
    [string]$Versao = '1.3.1'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Raiz = Split-Path -Parent $PSScriptRoot
$Py   = Join-Path $Raiz '.venv\Scripts\python.exe'
if (-not (Test-Path $Py)) { throw "Crie a .venv antes (scripts\run_dev.cmd faz isso)." }

Push-Location $Raiz
try {
    & $Py -m pip install --quiet -r requirements.txt pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "falha ao instalar dependencias de build" }

    & $Py -m PyInstaller --noconfirm --clean --windowed --onedir `
        --name pet-desktop `
        --paths src `
        --add-data "assets;assets" `
        --exclude-module pytest `
        src\pet_desktop\__main__.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou" }

    $Zip = Join-Path $Raiz "dist\pet-desktop-v$Versao-windows.zip"
    if (Test-Path $Zip) { Remove-Item $Zip -Force }
    Compress-Archive -Path (Join-Path $Raiz 'dist\pet-desktop') -DestinationPath $Zip
    Write-Host "OK: $Zip"
}
finally {
    Pop-Location
}
