param([string]$Contact, [switch]$Check)
$ErrorActionPreference = 'Stop'
$rootPath = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $rootPath '.env'
$contactPattern = '^(?:(?:mailto:)?[^\s@()]+@[^\s@()]+\.[^\s@()]+|https://[^\s()]+)$'
if ($Check) {
    if (-not (Test-Path -LiteralPath $envPath)) { throw 'Missing .env. Run scripts/make_env.ps1 -Contact <email>.' }
    $values = @{}
    Get-Content -LiteralPath $envPath | ForEach-Object {
        if ($_ -match '^\s*([A-Z_]+)\s*=\s*(.*?)\s*$') {
            $values[$Matches[1]] = $Matches[2].Trim('"', "'")
        }
    }
    foreach ($setting in 'POSTGRES_PASSWORD','DIDEBAN_ADMIN_TOKEN','DIDEBAN_CRAWLER_CONTACT') {
        $override = [Environment]::GetEnvironmentVariable($setting)
        if ($null -ne $override) { $values[$setting] = $override }
    }
    if ($values['POSTGRES_PASSWORD'] -cnotmatch '^[A-Za-z0-9_-]{24,}$') { throw 'Set a URL-safe POSTGRES_PASSWORD of at least 24 characters in .env.' }
    if ($values['DIDEBAN_ADMIN_TOKEN'] -cnotmatch '^[!-~]{32,}$') { throw 'Set a DIDEBAN_ADMIN_TOKEN of at least 32 ASCII characters in .env.' }
    if ($values['DIDEBAN_CRAWLER_CONTACT'] -notmatch $contactPattern) { throw 'Set DIDEBAN_CRAWLER_CONTACT to a monitored email or HTTPS URL.' }
    return
}
if ($Contact -notmatch $contactPattern) { throw 'Pass -Contact with a monitored email or HTTPS URL.' }
if (Test-Path -LiteralPath $envPath) { throw '.env already exists.' }
function New-Secret {
    $bytes = New-Object byte[] 32
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($bytes) } finally { $random.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
}
$config = @("POSTGRES_PASSWORD=$(New-Secret)", "DIDEBAN_ADMIN_TOKEN=$(New-Secret)", "DIDEBAN_CRAWLER_CONTACT=$Contact", 'BRAVE_ENABLED=0')
$stream = [System.IO.File]::Open($envPath, [System.IO.FileMode]::CreateNew)
try {
    $writer = [System.IO.StreamWriter]::new($stream)
    try { $writer.WriteLine($config -join "`n") } finally { $writer.Dispose() }
} finally { $stream.Dispose() }
Write-Output 'Created .env. Run docker compose up --build.'
