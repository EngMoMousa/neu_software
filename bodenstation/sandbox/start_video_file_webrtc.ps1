$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $env:VIDEO_FILE) {
    throw "Setze zuerst VIDEO_FILE, z.B. `$env:VIDEO_FILE='C:\Pfad\zum\drohnenvideo.mp4'"
}

$env:DUMMY_SOURCE = "file"
.\start_dummy_webrtc.ps1
