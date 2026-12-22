# Chaos (a): stop the worker for a while, then bring it back. In-flight messages finish first
# (a graceful stop); everything that arrives meanwhile waits in the queue.
#   .\worker_stop.ps1 -Project reliefgrid-load -Seconds 60
param([string]$Project = 'reliefgrid-load', [int]$Seconds = 60)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$compose = @('compose', '-p', $Project, '-f', (Join-Path $root 'docker-compose.yml'))
function Now { [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000 }
"CHAOS_START $(Now) worker stopped"
& docker @compose stop worker | Out-Null
Start-Sleep -Seconds $Seconds
& docker @compose start worker | Out-Null
"CHAOS_END $(Now) worker started"
