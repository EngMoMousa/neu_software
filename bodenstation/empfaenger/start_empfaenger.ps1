$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
    py -3 -m venv .venv
}

& .\.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt
& .\.venv\Scripts\python.exe .\Reciever.py
