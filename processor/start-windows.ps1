# ClipForge personal-beta startup script. Run in PowerShell from this directory.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
Write-Host "ClipForge AI Processor Setup" -ForegroundColor Cyan
foreach ($tool in @("python", "ffmpeg", "ffprobe", "cloudflared")) {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
    throw "Missing $tool. Install it and ensure it is on PATH. See processor/README.md."
  }
}
if (-not (Test-Path ".venv\Scripts\python.exe")) {
  python -m venv .venv
}
& ".venv\Scripts\python.exe" -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
$key = Read-Host "Enter a strong private processor API key (at least 24 random characters)"
if ($key.Length -lt 24) { throw "Use a longer API key (24+ chars)" }
$env:PROCESSOR_API_KEY = $key
$env:ALLOWED_ORIGIN = "https://aiviralclipstool.harshrathore1640.workers.dev"
$env:WHISPER_DEVICE = "cpu"
$env:WHISPER_MODEL = "base"
Write-Host "Starting local video processor..." -ForegroundColor Green
$processor = Start-Process -FilePath (Resolve-Path ".venv\Scripts\python.exe").Path -ArgumentList "-m","uvicorn","main:app","--host","127.0.0.1","--port","8000" -PassThru -NoNewWindow
Start-Sleep -Seconds 4
try {
  $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 10
  if (-not $health.ok) { throw "Unhealthy response" }
} catch {
  Stop-Process -Id $processor.Id -ErrorAction SilentlyContinue
  throw "Backend did not become healthy: $_"
}
Write-Host "Processor is healthy. Starting temporary Cloudflare HTTPS tunnel..." -ForegroundColor Green
Write-Host "Copy the https://...trycloudflare.com URL below into the dashboard Processor settings." -ForegroundColor Yellow
Write-Host "Enter the same private API key in the dashboard. Do not share it." -ForegroundColor Yellow
Write-Host "Press Ctrl+C to stop. This tunnel URL changes every time." -ForegroundColor Yellow
try {
  & cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8000
} finally {
  Stop-Process -Id $processor.Id -ErrorAction SilentlyContinue
}
