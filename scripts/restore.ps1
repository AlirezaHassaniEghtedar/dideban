param(
    [Parameter(Mandatory)][string]$Path,
    [Parameter(Mandatory)][ValidatePattern('^dideban_restore[a-z0-9_]*$')][string]$Database,
    [switch]$Native,
    [string]$PgHost = '127.0.0.1',
    [int]$Port = 5432,
    [string]$Username = 'dideban'
)
$ErrorActionPreference = 'Stop'
$backupPath = (Resolve-Path -LiteralPath $Path).Path
if ($Native) {
    createdb -h $PgHost -p $Port -U $Username $Database
    if ($LASTEXITCODE -ne 0) { throw 'Could not create a fresh restore database.' }
    pg_restore -h $PgHost -p $Port -U $Username --exit-on-error --single-transaction -d $Database $backupPath
    if ($LASTEXITCODE -ne 0) { throw 'Native pg_restore failed.' }
} else {
    Push-Location (Split-Path -Parent $PSScriptRoot)
    try {
        $containerPath = "/tmp/dideban-$([guid]::NewGuid().ToString('N')).dump"
        docker compose cp $backupPath "postgres:$containerPath"
        if ($LASTEXITCODE -ne 0) { throw 'Copying the archive failed.' }
        docker compose exec -T postgres createdb -U $Username $Database
        if ($LASTEXITCODE -ne 0) { throw 'Could not create a fresh restore database.' }
        docker compose exec -T postgres pg_restore -U $Username --exit-on-error --single-transaction -d $Database $containerPath
        if ($LASTEXITCODE -ne 0) { throw 'Container pg_restore failed.' }
    } finally { Pop-Location }
}
Write-Output "Restored into new database $Database"
