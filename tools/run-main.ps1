#!/usr/bin/env pwsh
# run-main.ps1 - rotacja sesji main (PowerShell 7)
# Otwiera OpenCode CLI z agentem main; po wyjsciu z TUI, jesli istnieje marker .rotate, otwiera swieza sesje.
# UWAGA (ADR-0001 spike 14): plugin NIE konczy TUI sam; user wychodzi (/exit/Ctrl+C). Marker sprawdzany po wyjsciu.
param([string[]]$Args = @())

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

# Katalog repo = rodzic katalogu skryptu (nie biezacy!)
$ROOT = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$WORK = Join-Path $ROOT "work/state"
if (-not (Test-Path $WORK)) { New-Item -ItemType Directory -Path $WORK -Force | Out-Null }
$ROTATE = Join-Path $WORK ".rotate"

# Realny CLI na tej maszynie to opencode-cli (nie 'opencode'); szukamy shimu, potem PATH, potem znanej lokalizacji.
$OCPATHS = @(
    (Get-Command opencode-cli -ErrorAction SilentlyContinue),
    (Get-Command opencode -ErrorAction SilentlyContinue)
) | Where-Object { $_ } | Select-Object -First 1 -ExpandProperty Source
if (-not $OCPATHS) {
    $candidate = Join-Path $env:LOCALAPPDATA "Programs/@opencode-aidesktop/resources/opencode-cli.exe"
    if (Test-Path $candidate) { $OCPATHS = $candidate }
}
if (-not $OCPATHS) { throw "Nie znaleziono opencode-cli. Dodaj shim/PATH (ADR-0001 D3) lub ustaw sciezke." }

Write-Host "Repo: $ROOT"
Write-Host "OpenCode CLI: $OCPATHS"
Write-Host "Rotacja: po wyjsciu z TUI + marker $ROTATE (protocol: tools/new-id session + session-handoff + tools/state)."

while ($true) {
    if (Test-Path $ROTATE) { Remove-Item -Path $ROTATE -Force }
    Write-Host "MAIN - sesja"
    & $OCPATHS --agent main @Args
    $code = $LASTEXITCODE
    if ($code -ne 0) { Write-Host "Sesja zakonczona z kodem $code." }
    if (Test-Path $ROTATE) {
        Write-Host "Rotacja: marker .rotate. Otwieram swieza sesje main."
        continue
    }
    break
}
