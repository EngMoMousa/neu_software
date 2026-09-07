$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

& .\.venv\Scripts\python.exe -m pip install --disable-pip-version-check websockets
& .\.venv\Scripts\python.exe .\dummy_signaling_client.py
