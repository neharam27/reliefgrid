# Chaos (b): restart Postgres. Intake cannot write while it is down, so it answers 5xx or nothing;
# a client that tries again with the same key must still end up with exactly one message.
#   .\postgres_restart.ps1 -Project reliefgrid-load
param([string]$Project = 'reliefgrid-load')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$compose = @('compose', '-p', $Project, '-f', (Join-Path $root 'docker-compose.yml'))
function Now { [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000 }
"CHAOS_START $(Now) postgres restarting"
& docker @compose restart db | Out-Null
# "restart" returns when the container is up, not when the database accepts connections.
for ($i = 0; $i -lt 60; $i++) {
    & docker @compose exec -T db pg_isready -h 127.0.0.1 -U reliefgrid -d reliefgrid *> $null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Seconds 1
}
"CHAOS_END $(Now) postgres accepting connections"
