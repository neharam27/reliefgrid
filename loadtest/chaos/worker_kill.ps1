# Chaos (d): kill the worker with SIGKILL while it holds messages, and start it again at once.
# Nothing acknowledges what it was working on, so those messages must come back when the queue's
# visibility timeout runs out (60 s) and be processed once.
#   .\worker_kill.ps1 -Project reliefgrid-load
param([string]$Project = 'reliefgrid-load', [int]$Seconds = 5)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$compose = @('compose', '-p', $Project, '-f', (Join-Path $root 'docker-compose.yml'))
function Now { [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000 }
"CHAOS_START $(Now) worker killed"
& docker @compose kill -s KILL worker | Out-Null
Start-Sleep -Seconds $Seconds
& docker @compose start worker | Out-Null
"CHAOS_END $(Now) worker started"
