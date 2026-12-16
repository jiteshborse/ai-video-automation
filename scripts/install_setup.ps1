param(
    [switch]$AnalyzeRefs
)

$ErrorActionPreference = "Stop"
$Root = "D:\AI-Shorts-Studio"
Set-Location $Root

Write-Host "=== AI Shorts Studio — Environment & Dual-Mode Setup Check ===" -ForegroundColor Cyan

# 1. Python virtual environment check
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    Write-Host "Creating Python virtual environment (.venv)..." -ForegroundColor Yellow
    python -m venv .venv
}

Write-Host "Checking Python packages..." -ForegroundColor Cyan
& $Py -c "import studio, kokoro_onnx, faster_whisper, playwright, pydantic, PIL, soundfile, scipy; print('Python core dependencies OK')"

# 2. FFmpeg / FFprobe check
$Ffmpeg = Join-Path $Root "bin\ffmpeg.exe"
$Ffprobe = Join-Path $Root "bin\ffprobe.exe"
if (-not (Test-Path $Ffmpeg) -or -not (Test-Path $Ffprobe)) {
    Write-Warning "FFmpeg/FFprobe missing from $Root\bin\. Install FFmpeg GPL build into $Root\bin\."
} else {
    Write-Host "FFmpeg & FFprobe found in $Root\bin\" -ForegroundColor Green
}

# 3. Node.js & Three.js web_cinematic check
$WebCin = Join-Path $Root "web_cinematic"
if (Get-Command node -ErrorAction SilentlyContinue) {
    if (-not (Test-Path (Join-Path $WebCin "node_modules\three\build\three.module.js"))) {
        Write-Host "Installing Three.js inside $WebCin..." -ForegroundColor Yellow
        Push-Location $WebCin
        npm install --no-audit --no-fund
        Pop-Location
    } else {
        Write-Host "Three.js (web_cinematic\node_modules\three) OK" -ForegroundColor Green
    }
} else {
    Write-Warning "Node.js not detected on PATH. Install Node.js LTS to enable Mode B Three.js installation."
}

# 4. Preserve existing .env (never overwrite real credentials!)
$EnvFile = Join-Path $Root ".env"
$EnvExample = Join-Path $Root ".env.example"
if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "Created starter .env from .env.example (fill credentials if using YouTube upload)." -ForegroundColor Yellow
} else {
    Write-Host "Existing .env preserved." -ForegroundColor Green
}

# 5. Initialize directories & database migration
& $Py -c "from studio.config import CONFIG; from studio.history import HistoryStore; CONFIG.ensure_dirs(); HistoryStore(); print('Directories & SQLite schema ready')"

if ($AnalyzeRefs) {
    Write-Host "Scanning reference clips in D:\reference clips..." -ForegroundColor Cyan
    & $Py -m studio.cli analyze-refs --frames 6
}

Write-Host "=== Setup Check Complete ===" -ForegroundColor Green
