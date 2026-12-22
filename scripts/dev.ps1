#!/usr/bin/env pwsh
# Windows equivalent of the Makefile:  .\scripts\dev.ps1 <command>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('up', 'down', 'logs', 'migrate', 'seed', 'replay', 'test-backend', 'test-frontend',
        'pwa', 'e2e', 'eval', 'loadtest', 'fmt', 'lint')]
    [string]$Command
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

function Invoke-Step([string]$Directory, [string]$Exe, [string[]]$Arguments) {
    Push-Location (Join-Path $root $Directory)
    try {
        & $Exe @Arguments
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    finally { Pop-Location }
}

switch ($Command) {
    'up' { Invoke-Step '.' docker @('compose', 'up', '-d', '--build', '--wait') }
    'down' { Invoke-Step '.' docker @('compose', 'down') }
    'logs' { Invoke-Step '.' docker @('compose', 'logs', '-f') }
    'migrate' { Invoke-Step '.' docker @('compose', 'run', '--rm', 'migrate') }
    'seed' { Invoke-Step '.' docker @('compose', 'run', '--rm', 'api', 'python', '-m', 'scripts.seed') }
    # A simulated flood night against the running stack, three minutes long. Watch /coord.
    'replay' { Invoke-Step '.' docker @('compose', 'exec', 'api', 'python', '-m', 'scripts.simulate_flood') }
    'test-backend' { Invoke-Step 'backend' uv @('run', 'pytest') }
    'test-frontend' { Invoke-Step 'frontend' pnpm @('test') }
    # The built app with its service worker, to try offline mode: http://localhost:4173
    'pwa' {
        Invoke-Step 'frontend' pnpm @('build')
        Invoke-Step 'frontend' pnpm @('preview')
    }
    'e2e' { Invoke-Step 'frontend' pnpm @('e2e') }
    'eval' { Invoke-Step 'backend' uv @('run', 'python', '-m', 'ai.eval.run_eval', '--provider', 'fake') }
    # 10 minutes of load against its own stack, then the checks. Other scenarios: loadtest/run.py
    'loadtest' { Invoke-Step '.' python @('loadtest/run.py', 'baseline') }
    'fmt' {
        Invoke-Step 'backend' uv @('run', 'ruff', 'format', '.')
        Invoke-Step 'backend' uv @('run', 'ruff', 'check', '--fix', '.')
    }
    'lint' {
        Invoke-Step 'backend' uv @('run', 'ruff', 'check', '.')
        Invoke-Step 'backend' uv @('run', 'ruff', 'format', '--check', '.')
        Invoke-Step 'backend' uv @('run', 'mypy')
    }
}
