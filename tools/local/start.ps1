$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$envFile = Join-Path $root ".env"
$python = Join-Path $root ".venv\Scripts\python.exe"
$vite = Join-Path $root "frontend\node_modules\vite\bin\vite.js"
$runDirectory = Join-Path $root ".local-run"

if (-not (Test-Path $envFile)) {
    throw ".env is missing. Run install.bat to create it from .env.example."
}
if (-not (Test-Path $python)) {
    throw "Backend dependencies are missing. Run install.bat first."
}
if (-not (Test-Path $vite)) {
    throw "Frontend dependencies are missing. Run install.bat first."
}

foreach ($line in Get-Content $envFile) {
    $trimmed = $line.Trim()
    if (-not $trimmed -or $trimmed.StartsWith("#")) {
        continue
    }
    $separator = $trimmed.IndexOf("=")
    if ($separator -lt 1) {
        throw "Invalid .env line. Use KEY=value without spaces around the equals sign."
    }
    $name = $trimmed.Substring(0, $separator).Trim()
    $value = $trimmed.Substring($separator + 1).Trim()
    if ($name -notmatch "^[A-Za-z_][A-Za-z0-9_]*$") {
        throw "Invalid environment variable name in .env: $name"
    }
    [Environment]::SetEnvironmentVariable($name, $value, "Process")
}
if (-not $env:APP_ENV) {
    $env:APP_ENV = "development"
}
if (-not $env:UPSTREAM_PROVIDER) {
    $env:UPSTREAM_PROVIDER = "disabled"
}

function Get-TrackedProcess([string] $file) {
    if (-not (Test-Path $file)) {
        return $null
    }
    try {
        $record = Get-Content $file -Raw | ConvertFrom-Json
        $process = Get-Process -Id ([int]$record.Id) -ErrorAction Stop
        if ($process.StartTime.ToUniversalTime().Ticks -eq [long]$record.StartTimeTicks) {
            return $process
        }
    } catch {
        Remove-Item $file -Force -ErrorAction SilentlyContinue
    }
    return $null
}

function Test-PortAvailable([int] $port) {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $port)
    try {
        $listener.Start()
        return $true
    } catch {
        return $false
    } finally {
        $listener.Stop()
    }
}

New-Item -ItemType Directory -Path $runDirectory -Force | Out-Null
$backendRecord = Join-Path $runDirectory "backend.json"
$frontendRecord = Join-Path $runDirectory "frontend.json"
$backendProcess = Get-TrackedProcess $backendRecord
$frontendProcess = Get-TrackedProcess $frontendRecord

if (-not $backendProcess -and -not (Test-PortAvailable 8000)) {
    throw "Port 8000 is already in use. Stop the other service or change the backend port before starting this app."
}
if (-not $frontendProcess -and -not (Test-PortAvailable 5173)) {
    throw "Port 5173 is already in use. Stop the other service or change the frontend port before starting this app."
}

if (-not $backendProcess) {
    $backendProcess = Start-Process -FilePath $python `
        -ArgumentList @("-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8000") `
        -WorkingDirectory $root -PassThru -WindowStyle Normal
    @{ Id = $backendProcess.Id; StartTimeTicks = $backendProcess.StartTime.ToUniversalTime().Ticks } |
        ConvertTo-Json | Set-Content -Path $backendRecord -Encoding ASCII
    Write-Host "Started backend (PID $($backendProcess.Id))."
} else {
    Write-Host "Backend is already running (PID $($backendProcess.Id))."
}

if (-not $frontendProcess) {
    $frontendProcess = Start-Process -FilePath "node.exe" `
        -ArgumentList @($vite, "--host", "127.0.0.1", "--port", "5173", "--strictPort") `
        -WorkingDirectory (Join-Path $root "frontend") -PassThru -WindowStyle Normal
    @{ Id = $frontendProcess.Id; StartTimeTicks = $frontendProcess.StartTime.ToUniversalTime().Ticks } |
        ConvertTo-Json | Set-Content -Path $frontendRecord -Encoding ASCII
    Write-Host "Started frontend (PID $($frontendProcess.Id))."
} else {
    Write-Host "Frontend is already running (PID $($frontendProcess.Id))."
}

$ready = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    try {
        $api = Invoke-RestMethod "http://127.0.0.1:8000/health/ready" -TimeoutSec 2
        $proxy = Invoke-RestMethod "http://127.0.0.1:5173/health/ready" -TimeoutSec 2
        $page = Invoke-WebRequest "http://127.0.0.1:5173/" -TimeoutSec 2 -UseBasicParsing
        if ($api.status -eq "ok" -and $proxy.status -eq "ok" -and $page.StatusCode -eq 200) {
            $ready = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 1
    }
}
if (-not $ready) {
    throw "The local servers did not become ready. Check the backend and frontend console windows for startup errors."
}

Write-Host "Backend ready at http://127.0.0.1:8000"
Write-Host "Frontend ready at http://127.0.0.1:5173; its /health route successfully reached the backend."
if ($env:UPSTREAM_PROVIDER -eq "disabled") {
    Write-Host "Live provider access is disabled. Review provider permitted-use requirements before enabling it in .env."
}
Start-Process "http://127.0.0.1:5173"
