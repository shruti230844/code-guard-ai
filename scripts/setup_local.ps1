# One-time local setup for running the project in VS Code on Windows (no containers).
# Run from the project root:  powershell -ExecutionPolicy Bypass -File scripts/setup_local.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

# Find a Python 3.12 interpreter. Tried in order: the 'py' launcher (python.org installer),
# python3.12 / python on PATH (the Microsoft Store stub in WindowsApps is skipped), and
# 'uv python find --system' (uv-managed Pythons). Every candidate's version is checked.
function Find-Python312 {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $p = & py -3.12 -c "import sys; print(sys.executable)"
        if ($LASTEXITCODE -eq 0 -and $p) { $candidates += "$p".Trim() }
    }
    foreach ($name in @("python3.12", "python")) {
        $cmd = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue |
            Where-Object { $_.Source -notlike "*\WindowsApps\*" } | Select-Object -First 1
        if ($cmd) { $candidates += $cmd.Source }
    }
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        # --system: ignore any project .venv, which uv would otherwise return first
        $p = & uv python find --system 3.12
        if ($LASTEXITCODE -eq 0 -and $p) { $candidates += "$p".Trim() }
    }
    foreach ($exe in $candidates) {
        $ver = & $exe -c "import sys; print('%d.%d' % sys.version_info[:2])"
        if ($LASTEXITCODE -eq 0 -and "$ver".Trim() -eq "3.12") { return $exe }
    }
    return $null
}

if (-not (Test-Path ".venv")) {
    $python = Find-Python312
    if (-not $python) {
        Write-Error "Python 3.12 not found (tried 'py -3.12', python3.12, python and 'uv python find'). Install Python 3.12 first."
    }
    Write-Host "Creating virtual environment (.venv) with $python ..."
    & $python -m venv .venv
    if ($LASTEXITCODE -ne 0) { Write-Error "Creating .venv failed." }
}

Write-Host "Installing dependencies ..."
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { Write-Error "pip install -r requirements-dev.txt failed (exit $LASTEXITCODE). Copy the error above and send it." }

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example. Open it and set the values you need (see docs/RUN_IN_VSCODE.md)."
}

foreach ($tool in @("git", "ollama")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        Write-Warning "$tool was not found on PATH. Install it before indexing or asking questions."
    }
}

Write-Host ""
Write-Host "Done. Next steps:"
Write-Host "  1. ollama pull nomic-embed-text   (and ollama pull llama3.2:1b if LLM_PROVIDER=ollama)"
Write-Host "  2. .\.venv\Scripts\python.exe -m pytest -q"
Write-Host "  3. .\.venv\Scripts\python.exe -m scripts.index_repo --mode full"
Write-Host "  4. Press F5 in VS Code and choose 'API (uvicorn, reload)', then open http://127.0.0.1:8000/app"
