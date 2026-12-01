<#
  Repository Intelligence Platform - Phase 1 environment discovery
  ----------------------------------------------------------------
  READ-ONLY. This script installs nothing, changes no settings and makes
  no network calls. It only reads hardware info and asks installed tools
  for their version.

  Run from a normal (non-admin) PowerShell window:
      powershell -ExecutionPolicy Bypass -File .\phase1_env_check.ps1

  Output: phase1_report.txt in the current folder. Paste or attach it back
  to Claude. Review it first - it contains machine specs and tool versions
  only (no usernames, tokens or file contents are collected).
#>

$ErrorActionPreference = 'SilentlyContinue'
$report = New-Object System.Collections.Generic.List[string]
function Add([string]$s) { $report.Add($s); Write-Host $s }
function Section([string]$t) { Add ''; Add ('=== ' + $t + ' ===') }

function Get-ToolVersion([string]$name, [string[]]$verArgs) {
    $cmd = Get-Command $name -ErrorAction SilentlyContinue
    if (-not $cmd) { return 'NOT FOUND' }
    try {
        $out = & $cmd.Source @verArgs 2>&1 | Select-Object -First 2
        return (($out | ForEach-Object { "$_".Trim() }) -join ' | ')
    } catch { return 'found, version check failed' }
}

Add ('Report generated: ' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'))

# ---------------- OS ----------------
Section 'Operating system'
$os = Get-CimInstance Win32_OperatingSystem
Add ("OS: {0} (build {1}, {2})" -f $os.Caption, $os.BuildNumber, $os.OSArchitecture)
$cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
Add ("Display version: {0}" -f $cv.DisplayVersion)

# ---------------- CPU ----------------
Section 'CPU'
foreach ($c in Get-CimInstance Win32_Processor) {
    Add ("CPU: {0}" -f $c.Name.Trim())
    Add ("Cores: {0}  Logical processors: {1}  Max clock: {2} MHz" -f $c.NumberOfCores, $c.NumberOfLogicalProcessors, $c.MaxClockSpeed)
    Add ("Virtualization enabled in firmware: {0}" -f $c.VirtualizationFirmwareEnabled)
}

# ---------------- Memory ----------------
Section 'Memory'
$totalGB = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
$freeGB  = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
Add ("Total RAM: $totalGB GB   Free now: $freeGB GB")

# ---------------- GPU ----------------
Section 'GPU'
foreach ($g in Get-CimInstance Win32_VideoController) {
    $vram = if ($g.AdapterRAM) { [math]::Round($g.AdapterRAM / 1GB, 1) } else { '?' }
    Add ("GPU: {0}  (driver {1}, reported VRAM ~{2} GB - WMI caps at 4 GB)" -f $g.Name, $g.DriverVersion, $vram)
}
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smi) {
    Add 'nvidia-smi:'
    & $smi.Source --query-gpu=name,memory.total,driver_version --format=csv,noheader 2>&1 | ForEach-Object { Add ("  $_") }
} else { Add 'nvidia-smi: NOT FOUND (no NVIDIA GPU or driver)' }

# ---------------- Storage ----------------
Section 'Storage'
foreach ($d in Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3') {
    Add ("Drive {0}  size {1} GB  free {2} GB" -f $d.DeviceID, [math]::Round($d.Size/1GB,0), [math]::Round($d.FreeSpace/1GB,0))
}
foreach ($p in Get-PhysicalDisk) {
    Add ("Physical disk: {0}  type {1}  bus {2}  {3} GB" -f $p.FriendlyName, $p.MediaType, $p.BusType, [math]::Round($p.Size/1GB,0))
}

# ---------------- Virtualization / WSL ----------------
Section 'Virtualization and WSL'
$cs = Get-CimInstance Win32_ComputerSystem
Add ("Hypervisor present (running): {0}" -f $cs.HypervisorPresent)
$wsl = Get-Command wsl.exe -ErrorAction SilentlyContinue
if ($wsl) {
    # wsl.exe prints UTF-16; strip NULs so it reads cleanly
    $st = (& wsl.exe --status 2>&1 | Out-String) -replace "`0", ''
    Add 'wsl --status:'; $st.Trim().Split("`n") | ForEach-Object { Add ("  " + $_.Trim()) }
    $ver = (& wsl.exe --version 2>&1 | Out-String) -replace "`0", ''
    Add 'wsl --version:'; $ver.Trim().Split("`n") | ForEach-Object { Add ("  " + $_.Trim()) }
    $lst = (& wsl.exe -l -v 2>&1 | Out-String) -replace "`0", ''
    Add 'wsl -l -v:'; $lst.Trim().Split("`n") | ForEach-Object { Add ("  " + $_.Trim()) }
} else { Add 'wsl.exe: NOT FOUND' }
$wslcfg = Join-Path $env:USERPROFILE '.wslconfig'
if (Test-Path $wslcfg) { Add '.wslconfig exists:'; Get-Content $wslcfg | ForEach-Object { Add ("  $_") } }
else { Add '.wslconfig: not present (WSL uses defaults: 50% RAM, all CPUs)' }

# ---------------- Containers ----------------
Section 'Container tooling'
Add ("podman: " + (Get-ToolVersion 'podman' @('--version')))
if (Get-Command podman -ErrorAction SilentlyContinue) {
    Add 'podman machine list:'
    & podman machine list 2>&1 | ForEach-Object { Add ("  $_") }
    Add 'podman machine inspect (cpus / memory / disk):'
    & podman machine inspect --format '{{.Name}} cpus={{.Resources.CPUs}} memMB={{.Resources.Memory}} diskGB={{.Resources.DiskSize}} state={{.State}} rootful={{.Rootful}}' 2>&1 | ForEach-Object { Add ("  $_") }
}
Add ("podman-compose: " + (Get-ToolVersion 'podman-compose' @('--version')))
Add ("docker-compose (compose provider): " + (Get-ToolVersion 'docker-compose' @('--version')))
Add ("docker CLI: " + (Get-ToolVersion 'docker' @('--version')))
$dd = Get-Process 'Docker Desktop' -ErrorAction SilentlyContinue
Add ("Docker Desktop running: " + [bool]$dd)

# ---------------- Dev tools ----------------
Section 'Developer tools'
Add ("git: "     + (Get-ToolVersion 'git' @('--version')))
Add ("gh: "      + (Get-ToolVersion 'gh' @('--version')))
Add ("node: "    + (Get-ToolVersion 'node' @('--version')))
Add ("npm: "     + (Get-ToolVersion 'npm' @('--version')))
Add ("pnpm: "    + (Get-ToolVersion 'pnpm' @('--version')))
Add ("python: "  + (Get-ToolVersion 'python' @('--version')))
Add ("py launcher: " + (Get-ToolVersion 'py' @('-0')))
Add ("uv: "      + (Get-ToolVersion 'uv' @('--version')))
Add ("claude (Claude Code CLI): " + (Get-ToolVersion 'claude' @('--version')))
Add ("ollama: "  + (Get-ToolVersion 'ollama' @('--version')))
Add ("java: "    + (Get-ToolVersion 'java' @('-version')))
Add ("adb: "     + (Get-ToolVersion 'adb' @('version')))

# ---------------- Android ----------------
Section 'Android'
Add ("ANDROID_HOME: " + $env:ANDROID_HOME)
Add ("ANDROID_SDK_ROOT: " + $env:ANDROID_SDK_ROOT)
Add ("JAVA_HOME: " + $env:JAVA_HOME)
$sdkGuess = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
Add ("Default SDK folder exists ($sdkGuess): " + (Test-Path $sdkGuess))
$asPaths = @("$env:ProgramFiles\Android\Android Studio", "$env:LOCALAPPDATA\Programs\Android Studio")
foreach ($p in $asPaths) { if (Test-Path $p) { Add ("Android Studio found: $p") } }
$hv = Get-Command 'emulator' -ErrorAction SilentlyContinue
Add ("Android emulator on PATH: " + [bool]$hv)

# ---------------- Git config sanity (no secrets) ----------------
Section 'Git configuration (non-secret)'
if (Get-Command git -ErrorAction SilentlyContinue) {
    Add ("core.autocrlf = " + (& git config --global core.autocrlf))
    Add ("user.name set: "  + [bool](& git config --global user.name))
    Add ("user.email set: " + [bool](& git config --global user.email))
}
if (Get-Command gh -ErrorAction SilentlyContinue) {
    $auth = & gh auth status 2>&1 | Out-String
    Add ("gh logged in: " + ($auth -match 'Logged in'))
}

$out = Join-Path (Get-Location) 'phase1_report.txt'
$report | Out-File -FilePath $out -Encoding utf8
Write-Host ''
Write-Host "Saved: $out" -ForegroundColor Green
