# Baut openautoscore-setup.exe (auf Windows). Aufruf aus dem Projektordner:
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 [-Version 0.1.0]
# Voraussetzungen: Python 3.12 oder 3.13 (py-Launcher), Node.js 22 (npm), Inno Setup 6 (ISCC.exe).
param([string]$Version = "0.1.0")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Need($cmd, $hint) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "$cmd fehlt: $hint" }
}
Need "py" "Python 3.12/3.13 von python.org installieren"
Need "npm" "Node.js von nodejs.org installieren"

function Check($what) {
    if ($LASTEXITCODE -ne 0) { throw "$what fehlgeschlagen (Exit $LASTEXITCODE)" }
}

# pip-Aufruf mit langem Timeout und Wiederholungen: bei wackeliger Verbindung liefert
# PyPI sonst sporadisch "from versions: none", obwohl das Wheel existiert.
# Optional andere Paketquelle: $env:PIP_INDEX_URL = "https://.../simple"
function Pip([string[]]$pipArgs, [int]$tries = 4) {
    for ($i = 1; $i -le $tries; $i++) {
        .\.venv-win\Scripts\python -m pip @pipArgs --timeout 120 --retries 10
        if ($LASTEXITCODE -eq 0) { return }
        Write-Warning "pip fehlgeschlagen (Versuch $i/$tries), neuer Versuch ..."
        Start-Sleep -Seconds 5
    }
    throw "pip $($pipArgs -join ' ') nach $tries Versuchen fehlgeschlagen"
}

Write-Host "== Frontend bauen"
Push-Location scoreboard\frontend
npm ci; Check "npm ci"
npm run build; Check "npm run build"
Pop-Location

Write-Host "== Python-Umgebung"
if (-not (Test-Path .venv-win)) { py -3.12 -m venv .venv-win; Check "venv" }
Pip @("install", "--upgrade", "pip")
Pip @("install", "-r", "packaging\requirements-windows.txt")

Write-Host "== PyInstaller"
.\.venv-win\Scripts\python -m PyInstaller --noconfirm --clean packaging\openautoscore.spec
Check "PyInstaller"

Write-Host "== Installer"
$iscc = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 7\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $iscc) {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { $iscc = $cmd.Source }
}

if (-not $iscc) {
    Write-Warning "Inno Setup fehlt (jrsoftware.org). Das Programm liegt trotzdem fertig unter dist\openautoscore\openautoscore.exe"
    exit 1
}
Write-Host "ISCC: $iscc"
& $iscc "/DAppVersion=$Version" packaging\openautoscore.iss
if ($LASTEXITCODE -ne 0) { Write-Error "ISCC fehlgeschlagen ($LASTEXITCODE)"; exit $LASTEXITCODE }
Write-Host "Fertig: packaging\Output\openautoscore-setup.exe"