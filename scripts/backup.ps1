param(
    [Parameter(Mandatory)][string]$Path,
    [string]$Database = 'dideban',
    [switch]$Native,
    [string]$PgHost = '127.0.0.1',
    [int]$Port = 5432,
    [string]$Username = 'dideban'
)
$ErrorActionPreference = 'Stop'
$backupPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
if (Test-Path -LiteralPath $backupPath) { throw 'Backup destination already exists.' }
if ($Native) {
    pg_dump -h $PgHost -p $Port -U $Username -d $Database -Fc -f $backupPath
    if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed.' }
} else {
    Push-Location (Split-Path -Parent $PSScriptRoot)
    try {
        $containerPath = "/tmp/dideban-$([guid]::NewGuid().ToString('N')).dump"
        docker compose exec -T postgres pg_dump -U $Username -d $Database -Fc -f $containerPath
        if ($LASTEXITCODE -ne 0) { throw 'Container pg_dump failed.' }
        docker compose cp "postgres:$containerPath" $backupPath
        if ($LASTEXITCODE -ne 0) { throw 'Copying the backup failed.' }
    } finally { Pop-Location }
}
Write-Output "Backup written to $backupPath"
