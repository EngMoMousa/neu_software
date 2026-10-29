$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $env:VIDEO_FILE) {
    $preparedVideo = Get-ChildItem -Path $PSScriptRoot -Filter "prepared_*.mp4" -File |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($preparedVideo) { $env:VIDEO_FILE = $preparedVideo.FullName }
}

$sandboxPython = Join-Path $PSScriptRoot ".venv/Scripts/python.exe"
if (-not (Test-Path $sandboxPython)) {
    py -3 -m venv (Join-Path $PSScriptRoot ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Virtuelle Umgebung konnte nicht erstellt werden." }
}

& $sandboxPython -m pip install --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Sandbox-Abhaengigkeiten konnten nicht installiert werden." }
if ($env:DISABLE_YOLO -eq "0") {
    & $sandboxPython -m pip install --disable-pip-version-check ultralytics
    if ($LASTEXITCODE -ne 0) { throw "YOLO konnte nicht installiert werden." }
}
& $sandboxPython ./video_file_receiver.py @args
exit $LASTEXITCODE
