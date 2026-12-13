param([int]$SourceId)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..\..')
try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'BLOCKED: Docker executable is unavailable.' }
    docker compose version
    if ($LASTEXITCODE -ne 0) { throw 'BLOCKED: Compose v2 is unavailable.' }
    & scripts/make_env.ps1 -Check
    docker compose up -d --build --wait --wait-timeout 120
    if ($LASTEXITCODE -ne 0) { throw 'Compose build or startup failed.' }
    $base = 'http://127.0.0.1:8080'
    $ready = Invoke-RestMethod "$base/health/ready"
    $freshness = Invoke-RestMethod "$base/api/v1/freshness"
    if ($ready.status -ne 'ready') { throw 'API is not ready.' }
    Write-Output "API ready. Monitored sources: $($freshness.monitored_sources). Active: $($freshness.active_count)."
    if (-not $SourceId) { throw 'BLOCKED: pass -SourceId for an explicitly reviewed, enabled source.' }
    $adminToken = $env:DIDEBAN_ADMIN_TOKEN
    if (-not $adminToken) {
        $tokenLine = Get-Content -LiteralPath .env | Where-Object { $_ -match '^\s*DIDEBAN_ADMIN_TOKEN\s*=' } | Select-Object -First 1
        $adminToken = ($tokenLine -split '=', 2)[1].Trim().Trim('"', "'")
    }
    $headers = @{Authorization = "Bearer $adminToken"}
    $job = Invoke-RestMethod "$base/api/v1/admin/sources/$SourceId/crawl" -Method POST -Headers $headers -ContentType 'application/json' -Body '{}'
    $deadline = (Get-Date).AddMinutes(2)
    do {
        $status = Invoke-RestMethod "$base/api/v1/admin/status" -Headers $headers
        $result = $status.jobs | Where-Object id -EQ $job.job_id
        if ($result.state -eq 'done') {
            $source = $status.sources | Where-Object id -EQ $SourceId
            if (-not $source.last_success) { throw 'Completed job has no recorded source success.' }
            Write-Output "Job $($job.job_id) completed. Last successful fetch: $($source.last_success)."
            return
        }
        if ($result.state -eq 'failed') { throw "Job $($job.job_id) failed with $($result.last_error)." }
        Start-Sleep -Seconds 3
    } while ((Get-Date) -lt $deadline)
    throw "Job $($job.job_id) did not finish within the smoke-test window."
} finally { Pop-Location }
