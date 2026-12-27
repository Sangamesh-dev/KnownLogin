# Writes .env with random secrets. Run once, and again after an update: it adds only what is missing.
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Demo
param([switch]$Demo)
$ErrorActionPreference = 'Stop'
$target = Join-Path $PSScriptRoot '..\.env'
function New-Secret {
    $bytes = New-Object byte[] 32
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($bytes)
    $random.Dispose()
    # URL-safe base64 with padding, which is also the format of TOTP_KEY.
    [Convert]::ToBase64String($bytes).Replace('+', '-').Replace('/', '_')
}

if (Test-Path $target) {
    $old = [IO.File]::ReadAllText($target)
    if ($old -match '(?m)^APP_DB_PASSWORD=') { throw '.env already exists. It was not changed.' }
    # Written before the app had its own database user. The other secrets stay, because the database uses them.
    $gap = if ($old.EndsWith("`n")) { '' } else { "`r`n" }
    [IO.File]::AppendAllText($target, "${gap}APP_DB_PASSWORD=$((New-Secret).TrimEnd('='))`r`n")
    'Added APP_DB_PASSWORD to .env. Nothing else was changed.'
    return
}

$lines = Get-Content (Join-Path $PSScriptRoot '..\.env.example') | ForEach-Object {
    if ($_ -match '^(POSTGRES_PASSWORD|APP_DB_PASSWORD|REDIS_PASSWORD)=') { "$($Matches[1])=$((New-Secret).TrimEnd('='))" }
    elseif ($_ -match '^TOTP_KEY=') { "TOTP_KEY=$(New-Secret)" }
    elseif ($Demo -and $_ -match '^DEMO_MODE=') { 'DEMO_MODE=true' }
    else { $_ }
}
Set-Content -Path $target -Value $lines -Encoding ascii
"Wrote .env. DEMO_MODE is $($Demo.IsPresent.ToString().ToLower())."
