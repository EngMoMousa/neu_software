$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $env:VIDEO_FILE) {
    $preferredVideo = Join-Path $PSScriptRoot "prepared_174759-852025163.mp4"
    if (Test-Path $preferredVideo) {
        $env:VIDEO_FILE = $preferredVideo
    } else {
        $preparedVideo = Get-ChildItem -Path $PSScriptRoot -Filter "prepared_*.mp4" -File |
            Sort-Object LastWriteTime -Descending |
            Select-Object -First 1

        if ($preparedVideo) {
            $env:VIDEO_FILE = $preparedVideo.FullName
        } else {
            throw "Setze zuerst VIDEO_FILE, z.B. `$env:VIDEO_FILE='C:\Pfad\zum\drohnenvideo.mp4'"
        }
    }
}

$receiverDir = Resolve-Path "..\empfaenger"
$receiverVenv = Join-Path $receiverDir ".venv\Scripts\python.exe"
$requirements = Join-Path $receiverDir "requirements.txt"
$defaultModel = Resolve-Path "..\models\yolov8n.pt" -ErrorAction SilentlyContinue

if (-not $env:YOLO_MODEL -and $defaultModel) {
    $env:YOLO_MODEL = $defaultModel.Path
}

if (-not $env:DISABLE_YOLO) {
    $env:DISABLE_YOLO = "1"
}

if (-not $env:CLASSIC_MODE) {
    $env:CLASSIC_MODE = "1"
}

if (-not $env:CLASSIC_VIEW) {
    $env:CLASSIC_VIEW = "overlay"
}

if (-not $env:CLASSIC_LABEL) {
    $env:CLASSIC_LABEL = "boat"
}

if (-not $env:CLASSIC_ROI_LEFT) {
    $env:CLASSIC_ROI_LEFT = "47"
}

if (-not $env:CLASSIC_ROI_RIGHT) {
    $env:CLASSIC_ROI_RIGHT = "72"
}

if (-not $env:MAP_SMOOTHING_WINDOW) {
    $env:MAP_SMOOTHING_WINDOW = "9"
}

if (-not $env:YOLO_CLASSES) {
    $env:YOLO_CLASSES = "boat"
}

if (-not $env:YOLO_CONF) {
    $env:YOLO_CONF = "0.20"
}

if (-not $env:YOLO_EVERY_N_FRAMES) {
    $env:YOLO_EVERY_N_FRAMES = "3"
}

if (-not $env:YOLO_IMGSZ) {
    $env:YOLO_IMGSZ = "640"
}

if (-not $env:DETECTION_HOLD_SECONDS) {
    $env:DETECTION_HOLD_SECONDS = "0.5"
}

if (-not $env:MANUAL_TARGET_LABEL) {
    $env:MANUAL_TARGET_LABEL = "boat"
}

if (-not $env:MANUAL_TRACK_EVERY_N_FRAMES) {
    $env:MANUAL_TRACK_EVERY_N_FRAMES = "2"
}

if (-not (Test-Path $receiverVenv)) {
    py -3 -m venv (Join-Path $receiverDir ".venv")
}

& $receiverVenv -m pip install --disable-pip-version-check -r $requirements
& $receiverVenv .\video_file_receiver.py
