<#
.SYNOPSIS
    One-click Windows launcher for TenderGuard (FastAPI backend + React/Vite dashboard).
.DESCRIPTION
    Verifies Python and Node/npm availability, generates the default synthetic dataset
    if data/*.csv files are missing, installs frontend npm dependencies if needed,
    and launches both servers with clean Ctrl+C teardown.
#>

[CmdletBinding()]
param(
    [int]$ApiPort = 8000,
    [int]$WebPort = 5173
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$DashboardDir = Join-Path $RepoRoot "tenderguard-dashboard"
$DataDir = Join-Path $RepoRoot "data"

Write-Host "=== TenderGuard Launcher ===" -ForegroundColor Cyan

# 1. Verify Python and Node/npm availability
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python was not found on PATH. Please install Python 3.11+ and retry."
    exit 1
}
if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Error "Node.js / npm was not found on PATH. Please install Node.js 18+ and retry."
    exit 1
}

$pyVer = & python --version 2>&1
$nodeVer = & node --version 2>&1
Write-Host "Python : $pyVer"
Write-Host "Node   : $nodeVer"

# 2. Generate default sample dataset if CSVs are missing
$requiredCsvs = @("tenders.csv", "bids.csv", "vendors.csv")
$missingCsv = $false
foreach ($csv in $requiredCsvs) {
    if (-not (Test-Path (Join-Path $DataDir $csv))) {
        $missingCsv = $true
        break
    }
}

if ($missingCsv) {
    Write-Host "Sample dataset missing in '$DataDir'. Generating default dataset (seed=42)..." -ForegroundColor Yellow
    Push-Location $RepoRoot
    try {
        & python -m tenderguard.data_generator --n-clean 500 --n-collusive 150 --seed 42 --out-dir data/
        if ($LASTEXITCODE -ne 0) {
            throw "Data generation failed with exit code $LASTEXITCODE."
        }
    }
    finally {
        Pop-Location
    }
}

# 3. Install frontend dependencies if node_modules is missing
if (-not (Test-Path (Join-Path $DashboardDir "node_modules"))) {
    Write-Host "Installing frontend dependencies in '$DashboardDir'..." -ForegroundColor Yellow
    Push-Location $DashboardDir
    try {
        & npm install --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) {
            throw "npm install failed with exit code $LASTEXITCODE."
        }
    }
    finally {
        Pop-Location
    }
}

# 4. Launch FastAPI backend and Vite frontend as managed child processes
Write-Host ""
Write-Host "Starting FastAPI backend on http://127.0.0.1:$ApiPort ..." -ForegroundColor Green
$backendProc = Start-Process -FilePath "python" `
    -ArgumentList @("-m", "uvicorn", "tenderguard.api.app:app", "--host", "127.0.0.1", "--port", "$ApiPort") `
    -WorkingDirectory $RepoRoot `
    -PassThru `
    -NoNewWindow

Write-Host "Starting React/Vite dashboard on http://localhost:$WebPort ..." -ForegroundColor Green
$frontendProc = Start-Process -FilePath "npm.cmd" `
    -ArgumentList @("run", "dev", "--", "--port", "$WebPort") `
    -WorkingDirectory $DashboardDir `
    -PassThru `
    -NoNewWindow

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  TenderGuard Dashboard : http://localhost:$WebPort" -ForegroundColor White
Write-Host "  TenderGuard API Docs  : http://127.0.0.1:$ApiPort/docs" -ForegroundColor White
Write-Host "  Press Ctrl+C to stop both servers cleanly." -ForegroundColor Yellow
Write-Host "============================================================" -ForegroundColor Cyan

try {
    while (-not $backendProc.HasExited -and -not $frontendProc.HasExited) {
        Start-Sleep -Milliseconds 500
    }
}
finally {
    Write-Host "`nStopping TenderGuard servers..." -ForegroundColor Yellow
    foreach ($proc in @($frontendProc, $backendProc)) {
        if ($null -ne $proc -and -not $proc.HasExited) {
            try {
                Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
            }
            catch {
                # Ignore already-exited processes
            }
        }
    }
    Write-Host "All TenderGuard servers stopped." -ForegroundColor Green
}
