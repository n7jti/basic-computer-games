$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$venv = Join-Path $scriptDir ".venv"

if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
    py -m venv $venv
}

& (Join-Path $venv "Scripts\python.exe") -m pip install --upgrade pip
& (Join-Path $venv "Scripts\python.exe") -m pip install -r (Join-Path $scriptDir "requirements.txt")
