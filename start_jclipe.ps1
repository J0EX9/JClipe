$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Test-Path ".env")) {
    Write-Host "[ERROR] .env file not found. Copy .env.example to .env and add your GEMINI_API_KEY." -ForegroundColor Red
    exit 1
}

$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[ERROR] .venv not found at $VenvPython." -ForegroundColor Red
    exit 1
}

$env:PATH = "$(Join-Path $Root '.venv\Scripts');$env:PATH"

Write-Host "Starting JClipe Backend (FastAPI on http://127.0.0.1:8000)..." -ForegroundColor Cyan
$backend = Start-Process -FilePath $VenvPython -ArgumentList "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", "8000" -PassThru

Write-Host "Starting JClipe Frontend (Vite on http://localhost:5173)..." -ForegroundColor Cyan
$frontend = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "cd /d `"$Root\frontend`" && npm run dev" -PassThru

Start-Sleep -Seconds 3
Start-Process "http://localhost:5173"

Write-Host "JClipe OS is running! Press Ctrl+C or close the spawned windows to stop." -ForegroundColor Green
try {
    Wait-Process -Id $backend.Id
} finally {
    if (-not $frontend.HasExited) { Stop-Process -Id $frontend.Id -Force -ErrorAction SilentlyContinue }
}
