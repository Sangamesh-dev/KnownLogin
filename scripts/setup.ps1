# Writes .env with random secrets. Run once:
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Demo
param([switch]$Demo)
$ErrorActionPreference = 'Stop'
$target = Join-Path $PSScriptRoot '..\.env'
if (Test-Path $target) { throw '.env already exists. It was not changed.' }

function New-Secret {
    $bytes = New-Object byte[] 32
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($bytes)
    $random.Dispose()
    # URL-safe base64 with padding, which is also the format of TOTP_KEY.
    [Convert]::ToBase64String($bytes).Replace('+', '-').Replace('/', '_')
}

$lines = Get-Content (Join-Path $PSScriptRoot '..\.env.example') | ForEach-Object {
    if ($_ -match '^(POSTGRES_PASSWORD|REDIS_PASSWORD)=') { "$($Matches[1])=$((New-Secret).TrimEnd('='))" }
    elseif ($_ -match '^TOTP_KEY=') { "TOTP_KEY=$(New-Secret)" }
    elseif ($Demo -and $_ -match '^DEMO_MODE=') { 'DEMO_MODE=true' }
    else { $_ }
}
Set-Content -Path $target -Value $lines -Encoding ascii
"Wrote .env. DEMO_MODE is $($Demo.IsPresent.ToString().ToLower())."
