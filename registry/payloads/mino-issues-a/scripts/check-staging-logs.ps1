[CmdletBinding()]
param([string]$Container = "minocraft-staging", [int]$TimeoutSeconds = 240)
$ErrorActionPreference = "Stop"
$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
$ready = $false
while ((Get-Date) -lt $deadline) {
    $logs = docker logs $Container 2>&1 | Out-String
    if ($logs -match "Done \([0-9.]+s\)! For help, type") { $ready = $true; break }
    if ($logs -match "(?i)Could not load|Error occurred while enabling|Error loading plugin|Failed to load|Exception in thread") {
        Write-Error ("Startup log contains a load error: " + $logs)
        exit 1
    }
    Start-Sleep -Seconds 5
}
if (-not $ready) { Write-Error "Server did not reach ready marker within timeout."; docker logs $Container; exit 1 }
$finalLogs = docker logs $Container 2>&1 | Out-String
if ($finalLogs -match "(?i)Could not load|Error occurred while enabling|Error loading plugin|Failed to load|Exception in thread") {
    Write-Error ("Plugin load errors detected: " + $finalLogs)
    exit 1
}
Write-Host "PASS: server ready marker found; no plugin load errors detected."
