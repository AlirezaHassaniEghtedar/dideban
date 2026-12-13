# Dideban runbook

## Container operations

```powershell
docker compose up --build
docker compose ps
docker compose logs -f api worker beat
docker compose stop
docker compose up -d
```

`stop` preserves the database volume. API readiness requires the schema. `/api/v1/freshness` reflects acquisition. Observe the latest cycle, heartbeat, job queue and source fetch status through authenticated `/api/v1/admin/status`. A blank last-success value means no successful acquisition has been recorded.

List pending records with `GET /api/v1/admin/review`. After reviewing the original notice, submit `POST /api/v1/admin/opportunities/{id}/moderate` with the current `document_id`, a decision of `approve`, `reject` or `retract`, and a reason. Approval requires a current primary source and deadline evidence. An outdated document ID returns HTTP 409.

## Native Windows setup and tests

Use Python 3.13 x64 and PostgreSQL. For the deterministic integration test, create an empty PostgreSQL database with a `dideban_test` prefix on an isolated instance. Use credentials provisioned for the instance.

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install --require-hashes -r backend/requirements.windows.lock
$env:PYTHONPATH = 'backend'
$env:DATABASE_URL = '<local test PostgreSQL URL using postgresql+psycopg2>'
.venv/Scripts/python.exe -m app.cli migrate
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 58090
```

For native scheduling, use the same environment in two terminals and run `python -m app.cli beat` and `python -m app.cli worker` with the project interpreter. A worker lock allows one acquisition worker. Run one scheduler. It records one durable cycle per 30-minute UTC slot. Check consecutive start slots using `SELECT slot, created_at FROM cycles ORDER BY slot DESC LIMIT 3;`.

In a separate shell, set `DIDEBAN_TEST_DATABASE_URL` to the fresh fixture database URL, then run `.venv/Scripts/python.exe -m unittest discover -s backend/tests -v`. Configure Playwright and Chromium in a development environment to run `python scripts/verify/browser.py`. Set `DIDEBAN_VERIFY_URL` to the empty instance being tested.

## Publisher onboarding

```powershell
docker compose run --rm worker python -m app.cli candidates
docker compose run --rm worker python -m app.cli source --entry "<approved HTTPS feed or index>" --prefix "<approved path>" --organization "<publisher>" --policy-url "<publisher policy URL>" --policy-notes "<rights and scope>" --reviewed-until "<YYYY-MM-DD>"
docker compose run --rm worker python -m app.cli set-source-status "<hostname>" disabled
```

Use `--primary` for confirmed primary publishers. Use `--auto-publish` only after documenting policy calibration. Rechecks are bounded per cycle. A persistent robots denial, unknown policy response or crawl-delay declaration requires source review. Preserve original URLs, timestamps, hashes and job IDs when investigating an ingest.

## Backup and restore

Use a non-destructive restore into a separate database. Container example commands:

```powershell
docker compose exec -T postgres pg_dump -U dideban -d dideban -Fc -f /tmp/dideban.dump
docker compose cp postgres:/tmp/dideban.dump ./dideban.dump
docker compose exec -T postgres createdb -U dideban dideban_restore
docker compose exec -T postgres pg_restore -U dideban --exit-on-error -d dideban_restore /tmp/dideban.dump
```

Store backups in authorized encrypted storage. Compare document, job and opportunity counts and sampled hashes after restore. Native PostgreSQL dump and restore were exercised against disposable databases. Container restore still needs verification.

## Linux VPS planning

Before deployment, provision separate least-privilege application and migration roles, protect admin routes at the reverse proxy, terminate TLS, restrict firewall exposure, cap ingress and log retention, and monitor the oldest job, actual freshness, heartbeat and backup age. Start sizing at 2–4 vCPU and 4–8 GB RAM and verify it with a reviewed crawl workload. Use pinned image digests in release environments and keep a database backup and previous image set for rollback. VPS steps remain pending production authorization and the live data gate.
