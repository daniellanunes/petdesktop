# Uso (a partir da raiz do projeto):
#   scripts\run_dev.cmd [opcoes]
#       Funciona no cmd, no PowerShell e com duplo clique, sem depender da ExecutionPolicy.
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\run_dev.ps1 [opcoes]
#       Rodar ".\scripts\run_dev.ps1" direto falha se a politica for Restricted/AllSigned.
# Opcoes:
#   -Reinstalar   reinstala as dependencias mesmo sem mudanca nos requirements
#   -RecriarVenv  apaga e recria a .venv (ex.: o Python base mudou)
#   -Testes       roda "python -m pytest -q" antes; se falhar, o app nao abre
# Para encerrar o app use Ctrl+Alt+Q (atalho global) ou "Sair" na bandeja. O log fica em logs\dev.log.
# Roteiro de teste manual: docs\TESTE-DEV.md
#
# Este arquivo usa so ASCII porque o PowerShell 5.1 le .ps1 sem BOM como ANSI.
#
# Programas nativos (pip, pytest, app) rodam com $ErrorActionPreference = 'Continue':
# no PowerShell 5.1, com 'Stop', cada linha escrita no stderr vira erro terminante quando
# a saida do script esta redirecionada (Tee-Object, *>, ISE). O app loga tudo no stderr.

[CmdletBinding()]
param(
    [switch]$Reinstalar,
    [switch]$RecriarVenv,
    [switch]$Testes
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Raiz         = Split-Path -Parent $PSScriptRoot
$Venv         = Join-Path $Raiz '.venv'
$PyVenv       = Join-Path $Venv 'Scripts\python.exe'
$Req          = Join-Path $Raiz 'requirements.txt'
$ReqDev       = Join-Path $Raiz 'requirements-dev.txt'
$Marcador     = Join-Path $Venv '.deps-dev.sha256'
$VersaoMinima = [version]'3.11'

function Stop-ComErro([string]$Mensagem) {
    Write-Host "ERRO: $Mensagem" -ForegroundColor Red
    exit 1
}

function Get-VersaoPython {
    param([string]$Exe, [string[]]$Argumentos = @())
    $codigo = "import sys; print('.'.join(map(str, sys.version_info[:3])))"
    try {
        $saida = & $Exe @Argumentos -c $codigo 2>$null
    } catch {
        return $null
    }
    if ($LASTEXITCODE -ne 0 -or -not $saida) { return $null }
    try { return [version](@($saida)[-1].ToString().Trim()) } catch { return $null }
}

function Find-Python {
    # Prefere o launcher "py" (3.12 e a versao alvo); depois python/python3 no PATH.
    # O alias da Microsoft Store (python.exe falso) falha na checagem e e ignorado.
    $candidatos = @()
    if (Get-Command py -CommandType Application -ErrorAction SilentlyContinue) {
        $candidatos += [pscustomobject]@{ Exe = 'py'; Args = @('-3.12') }
        $candidatos += [pscustomobject]@{ Exe = 'py'; Args = @('-3') }
    }
    foreach ($nome in @('python', 'python3')) {
        if (Get-Command $nome -CommandType Application -ErrorAction SilentlyContinue) {
            $candidatos += [pscustomobject]@{ Exe = $nome; Args = @() }
        }
    }
    foreach ($c in $candidatos) {
        $versao = Get-VersaoPython -Exe $c.Exe -Argumentos $c.Args
        if ($versao -and $versao -ge $VersaoMinima) {
            return [pscustomobject]@{ Exe = $c.Exe; Args = $c.Args; Versao = $versao }
        }
    }
    return $null
}

# --- 1. Python 3.11+ ---------------------------------------------------------
$python = Find-Python
if (-not $python) {
    Stop-ComErro ("Python $VersaoMinima+ nao encontrado. Instale com: " +
                  "winget install -e --id Python.Python.3.12  (e reabra o terminal)")
}
Write-Host "Python encontrado: $($python.Exe) $($python.Args -join ' ') -> $($python.Versao)"

# --- 2. .venv -----------------------------------------------------------------
if ($RecriarVenv -and (Test-Path $Venv)) {
    Write-Host "Removendo .venv existente..."
    Remove-Item -Recurse -Force $Venv
}

if (-not (Test-Path $PyVenv)) {
    if (Test-Path $Venv) {
        Stop-ComErro ".venv existe mas esta incompleta (sem Scripts\python.exe). Rode com -RecriarVenv."
    }
    Write-Host "Criando .venv..."
    $argsPy = $python.Args
    $ErrorActionPreference = 'Continue'
    & $python.Exe @argsPy -m venv $Venv
    $codigoVenv = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($codigoVenv -ne 0 -or -not (Test-Path $PyVenv)) {
        Stop-ComErro "Falha ao criar a .venv (codigo $codigoVenv)."
    }
}

$versaoVenv = Get-VersaoPython -Exe $PyVenv
if (-not $versaoVenv) {
    Stop-ComErro "O Python da .venv nao responde (Python base removido?). Rode com -RecriarVenv."
}
if ($versaoVenv -lt $VersaoMinima) {
    Stop-ComErro "A .venv usa Python $versaoVenv (minimo $VersaoMinima). Rode com -RecriarVenv."
}

# --- 3. Dependencias (so reinstala se os requirements mudarem) ---------------
foreach ($arquivo in @($Req, $ReqDev)) {
    if (-not (Test-Path $arquivo)) { Stop-ComErro "Arquivo nao encontrado: $arquivo" }
}

$hashes     = @($Req, $ReqDev) | ForEach-Object { (Get-FileHash -Algorithm SHA256 -Path $_).Hash }
$assinatura = ($hashes -join '|') + "|$versaoVenv"
$anterior   = ''
if (Test-Path $Marcador) { $anterior = ([string](Get-Content -Path $Marcador -Raw)).Trim() }

if ($Reinstalar -or $anterior -ne $assinatura) {
    Write-Host "Instalando dependencias..."
    $ErrorActionPreference = 'Continue'
    & $PyVenv -m pip install --disable-pip-version-check -r $Req -r $ReqDev
    $codigoPip = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($codigoPip -ne 0) { Stop-ComErro "pip install falhou (codigo $codigoPip)." }
    Set-Content -Path $Marcador -Value $assinatura -Encoding ascii
} else {
    Write-Host "Dependencias em dia (use -Reinstalar para forcar)."
}

# --- 4. Testes (opcional) e execucao --------------------------------------------
$pythonPathAnterior = $env:PYTHONPATH
$src = Join-Path $Raiz 'src'
if ($pythonPathAnterior) { $env:PYTHONPATH = "$src;$pythonPathAnterior" } else { $env:PYTHONPATH = $src }

$codigo = 1
$executarApp = $true
Push-Location $Raiz
try {
    $ErrorActionPreference = 'Continue'
    if ($Testes) {
        Write-Host "Rodando testes: python -m pytest -q" -ForegroundColor Cyan
        & $PyVenv -m pytest -q
        $codigoTestes = $LASTEXITCODE
        if ($codigoTestes -ne 0) {
            Write-Host "Testes falharam (codigo $codigoTestes); o app nao sera aberto." -ForegroundColor Red
            $codigo = $codigoTestes
            $executarApp = $false
        }
    }
    if ($executarApp) {
        Write-Host "Iniciando: python -m pet_desktop --dev   (Ctrl+Alt+Q encerra)" -ForegroundColor Cyan
        & $PyVenv -m pet_desktop --dev
        $codigo = $LASTEXITCODE
    }
} finally {
    $ErrorActionPreference = 'Stop'
    Pop-Location
    $env:PYTHONPATH = $pythonPathAnterior
}

if ($executarApp -and $codigo -ne 0) {
    Write-Host "pet_desktop terminou com codigo $codigo. Veja logs\dev.log." -ForegroundColor Yellow
}
exit $codigo
