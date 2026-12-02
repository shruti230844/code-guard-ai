# Start CodeGuard AI in Podman containers on Windows and show them.
#   powershell -ExecutionPolicy Bypass -File scripts\start_containers.ps1          start (builds on first run)
#   powershell -ExecutionPolicy Bypass -File scripts\start_containers.ps1 -Stop    stop (data is kept)
# Needs: Podman Desktop (with a running Podman machine and the Compose extension) and Ollama.
param([switch]$Stop)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$compose = @("compose", "-f", "compose.yaml", "-f", "compose.dev.yaml")

function Fail($message) { Write-Host "`n$message" -ForegroundColor Red; exit 1 }

if (-not (Get-Command podman -ErrorAction SilentlyContinue)) {
    Fail "Podman is not installed. Install Podman Desktop from https://podman-desktop.io, create the Podman machine, then run this again."
}
if ($Stop) {
    & podman @compose down
    Write-Host "CodeGuard AI containers stopped (data kept for the next start)." -ForegroundColor Green
    exit 0
}

Write-Host "1/5 Checking the Podman machine..." -ForegroundColor Cyan
podman info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "    Starting the Podman machine..."
    podman machine start
    podman info *> $null
    if ($LASTEXITCODE -ne 0) { Fail "The Podman machine is not running. Open Podman Desktop and start it (or create it), then run this again." }
}

Write-Host "2/5 Checking Ollama (AI models run on this computer)..." -ForegroundColor Cyan
try {
    $models = (Invoke-RestMethod http://localhost:11434/api/tags -TimeoutSec 5).models.name
    foreach ($m in @("nomic-embed-text", "llama3.2:1b")) {
        if (-not ($models | Where-Object { $_ -like "$m*" })) { Write-Host "    Downloading $m..."; ollama pull $m }
    }
} catch {
    Write-Host "    Ollama is not reachable: impact analysis still works; Ask and 'Explain with AI' need Ollama (https://ollama.com)." -ForegroundColor Yellow
}

Write-Host "3/5 Settings..." -ForegroundColor Cyan
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "    Created .env from .env.example (local Ollama, no sign-in needed)." }

Write-Host "4/5 Building and starting the containers (the first time takes 5-10 minutes)..." -ForegroundColor Cyan
& podman @compose up -d --build
if ($LASTEXITCODE -ne 0) { Fail "Starting the containers failed: see the messages above." }

Write-Host "5/5 Waiting for CodeGuard AI to answer..." -ForegroundColor Cyan
$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    try { if ((Invoke-RestMethod http://127.0.0.1:8000/health -TimeoutSec 3).status -eq "healthy") { $ready = $true; break } } catch { }
    Start-Sleep -Seconds 3
}
if (-not $ready) { Fail "CodeGuard AI did not start within 3 minutes. Show its log with: podman logs codeguard_api_1" }

Write-Host "`nCodeGuard AI is running in these containers:" -ForegroundColor Green
podman ps --filter "label=io.podman.compose.project=codeguard" --format "table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"
Write-Host "`nOpen http://127.0.0.1:8000/app  (also visible in Podman Desktop > Containers)" -ForegroundColor Green
Write-Host "Stop with: powershell -ExecutionPolicy Bypass -File scripts\start_containers.ps1 -Stop"
Start-Process "http://127.0.0.1:8000/app"
