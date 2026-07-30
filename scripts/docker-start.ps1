$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$HostBackendPort = if ($env:BACKEND_PORT) { $env:BACKEND_PORT } else { "" }
if (-not $HostBackendPort) {
    $EnvPath = Join-Path $RepoRoot ".env"
    if (Test-Path $EnvPath) {
        $PortLine = Get-Content $EnvPath | Where-Object { $_ -match '^\s*BACKEND_PORT\s*=' } | Select-Object -Last 1
        if ($PortLine) { $HostBackendPort = ($PortLine -split '=', 2)[1].Trim().Trim('"') }
    }
}
if (-not $HostBackendPort) { $HostBackendPort = "8000" }

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker was not found. Install and start Docker Desktop first."
}

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Desktop is not running or is not accessible."
}

& (Join-Path $PSScriptRoot "download-model.ps1")
if ($LASTEXITCODE -ne 0) { throw "Model preparation failed." }

Write-Host "Preparing the backend and frontend..."
$DeployMode = if ($env:LANDSCOPE_DEPLOY_MODE) { $env:LANDSCOPE_DEPLOY_MODE.ToLower() } else { "auto" }
if ($DeployMode -eq "auto") {
    $GitAvailable = $null -ne (Get-Command git -ErrorAction SilentlyContinue)
    if (-not $GitAvailable) {
        $DeployMode = "local"
    }
    else {
        git rev-parse --is-inside-work-tree *> $null
        if ($LASTEXITCODE -ne 0) {
            $DeployMode = "local"
        }
        else {
            $ChangedFiles = git status --porcelain -- backend frontend docker-compose.yml
            $DeployMode = if ($ChangedFiles) { "local" } else { "prebuilt" }
        }
    }
}

if ($DeployMode -eq "local") {
    Write-Host "Local source detected. Building and starting the current code..."
    docker compose up -d --build backend frontend
}
elseif ($DeployMode -eq "prebuilt") {
    Write-Host "Using prebuilt GitHub images; local build is the fallback."
    docker compose pull backend frontend
    if ($LASTEXITCODE -eq 0) {
        docker compose up -d --no-build backend frontend
    }
    else {
        Write-Host "Prebuilt images are unavailable. Building locally..."
        docker compose up -d --build backend frontend
    }
}
else {
    throw "LANDSCOPE_DEPLOY_MODE must be auto, local, or prebuilt."
}
if ($LASTEXITCODE -ne 0) { throw "Docker Compose startup failed." }

Write-Host "Waiting for the backend health check..."
for ($Attempt = 1; $Attempt -le 60; $Attempt++) {
    try {
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "http://127.0.0.1:$HostBackendPort/health" | Out-Null
        Write-Host ""
        Write-Host "Deployment succeeded."
        Write-Host "Frontend:   http://127.0.0.1:5173"
        Write-Host "Health:     http://127.0.0.1:$HostBackendPort/health"
        Write-Host "API docs:   http://127.0.0.1:$HostBackendPort/docs"
        exit 0
    }
    catch {
        Start-Sleep -Seconds 5
    }
}

docker compose ps
docker compose logs --tail=120 backend frontend
throw "The backend did not pass its health check in time."
