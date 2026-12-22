# Chaos (c): stop the queue for a while. Intake must still answer 202, because the message is
# written to Postgres first. The queue is in memory, so it comes back empty: the sweeper has to
# put every message that was waiting in it back.
#   .\queue_stop.ps1 -Project reliefgrid-load -Seconds 60
param([string]$Project = 'reliefgrid-load', [int]$Seconds = 60)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$compose = @('compose', '-p', $Project, '-f', (Join-Path $root 'docker-compose.yml'))
function Now { [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000 }
"CHAOS_START $(Now) queue stopped"
& docker @compose stop elasticmq | Out-Null
Start-Sleep -Seconds $Seconds
& docker @compose start elasticmq | Out-Null
"CHAOS_END $(Now) queue started"
