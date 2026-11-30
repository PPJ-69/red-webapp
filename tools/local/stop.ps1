$ErrorActionPreference = "Stop"
$runDirectory = Join-Path (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path ".local-run"

function Stop-TrackedProcess([string] $name, [string] $file) {
    if (-not (Test-Path $file)) {
        Write-Host "$name is not running."
        return
    }
    try {
        $record = Get-Content $file -Raw | ConvertFrom-Json
        $process = Get-Process -Id ([int]$record.Id) -ErrorAction Stop
        if ($process.StartTime.ToUniversalTime().Ticks -ne [long]$record.StartTimeTicks) {
            Remove-Item $file -Force
            Write-Host "$name is not running."
            return
        }
        Stop-Process -Id $process.Id -ErrorAction Stop
        [void]$process.WaitForExit(5000)
        Remove-Item $file -Force
        Write-Host "Stopped $name."
    } catch {
        Remove-Item $file -Force -ErrorAction SilentlyContinue
        Write-Host "$name has already stopped."
    }
}

Stop-TrackedProcess "frontend" (Join-Path $runDirectory "frontend.json")
Stop-TrackedProcess "backend" (Join-Path $runDirectory "backend.json")
