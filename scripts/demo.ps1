# Runs scripts/demo.py in a container next to the API, with a throwaway admin created
# through the CLI. Windows equivalent of scripts/demo.sh for machines without `sh`:
#   powershell -ExecutionPolicy Bypass -File scripts/demo.ps1
# The password is passed in an environment variable, never on a command line.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

function Invoke-Native {
    param([Parameter(Mandatory)][scriptblock]$Command)
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code ${LASTEXITCODE}: $Command"
    }
}

function New-RandomHex {
    param([int]$Bytes = 16)
    $buffer = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($buffer) } finally { $rng.Dispose() }
    -join ($buffer | ForEach-Object { $_.ToString('x2') })
}

$timestamp = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$env:DEMO_ADMIN_EMAIL = "demo-admin-$timestamp@demo.example"
$env:DEMO_ADMIN_PASSWORD = "demo-$(New-RandomHex)"
$env:ADMIN_PASSWORD = $env:DEMO_ADMIN_PASSWORD

try {
    Invoke-Native { docker compose up -d --wait api }
    Invoke-Native {
        docker compose run --rm --no-deps -e ADMIN_PASSWORD api `
            python -m app.cli create-admin --email $env:DEMO_ADMIN_EMAIL | Out-Null
    }
    Invoke-Native { docker compose --profile demo run --rm demo }
}
finally {
    Remove-Item Env:ADMIN_PASSWORD, Env:DEMO_ADMIN_PASSWORD, Env:DEMO_ADMIN_EMAIL `
        -ErrorAction SilentlyContinue
}
