param(
    [string]$Entry = "",
    [switch]$SkipTests
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# 1. venv
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Host "Criando .venv..."
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv .venv }
    else { & python -m venv .venv }
    if ($LASTEXITCODE -ne 0) { throw "Falha ao criar .venv" }
}

# 2. dependências
& $venvPy -m pip install -q --upgrade pip
if (Test-Path "requirements.txt") {
    & $venvPy -m pip install -q -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Falha no pip install -r requirements.txt" }
}

# 3. testes
if (-not $SkipTests -and (Test-Path "tests")) {
    & $venvPy -m pip install -q pytest
    & $venvPy -m pytest -q
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Testes falharam. Use -SkipTests para abrir o app mesmo assim." -ForegroundColor Red
        exit 1
    }
}

# 4. ponto de entrada
if (-not $Entry) {
    foreach ($c in "main.py", "app.py", "pet.py", "__main__.py") {
        if (Test-Path $c) { $Entry = $c; break }
    }
}
if (-not $Entry) {
    $cands = Get-ChildItem -Path $root -Filter *.py -File |
        Where-Object { Select-String -Path $_.FullName -Pattern '__name__\s*==\s*[''"]__main__[''"]' -Quiet }
    if ($cands.Count -eq 1) { $Entry = $cands[0].Name }
    elseif ($cands.Count -gt 1) {
        Write-Host "Vários candidatos, rode com -Entry <arquivo>:" -ForegroundColor Yellow
        $cands | ForEach-Object { Write-Host "  $($_.Name)" }
        exit 1
    }
    else { throw "Nenhum ponto de entrada encontrado. Rode com -Entry <arquivo>." }
}

# 5. executar em modo dev (warnings visíveis + traceback em crash nativo)
$env:PYTHONUTF8 = "1"
Write-Host "Iniciando $Entry em modo dev..." -ForegroundColor Cyan
$p = Start-Process -FilePath $venvPy -ArgumentList "-X", "dev", "`"$Entry`"" -NoNewWindow -PassThru
$null = $p.Handle   # garante que ExitCode fique disponível
Write-Host "PID $($p.Id). Para encerrar: Stop-Process -Id $($p.Id)" -ForegroundColor Cyan
$p.WaitForExit()
exit $p.ExitCode
