# دیده‌بان خدمت · Dideban

پایش اطلاعیه‌های عمومی امریه و جایگزین خدمت در دانشگاه‌ها، مراکز پژوهشی و سازمان‌های غیرنظامی.

The first implementation includes a PostgreSQL scheduler and job queue, source-policy registry, HTML/RSS/sitemap and PDF processing, conservative Persian extraction, audited moderation, and a Persian RTL search and archive. The application starts with an empty source registry. See the observed results and incomplete release gates in [acceptance](docs/acceptance.md).

## Start with Docker

1. Install and start Docker Desktop with Linux containers and Compose v2. See [Windows preflight](docs/preflight.md).
2. Copy `.env.example` to `.env` and set `POSTGRES_PASSWORD` to a generated, URL-safe password. Configure an operator contact before any source fetch.
3. Run `docker compose up --build` or `run.bat` on Windows.
4. Open `http://localhost:8080/`. Check `/health/ready` for database readiness and `/api/v1/freshness` for actual acquisition.

The Compose configuration targets x86-64. Day-to-day operation, native setup, source registration and backups are in the [runbook](docs/runbook.md).

## Access and configuration

Set `DIDEBAN_ADMIN_TOKEN` privately to a generated token of at least 32 characters. Send it as a Bearer token for the status, review, moderation and scoped failed-job retry routes. Keep the admin API local in this release.

Register a source through the CLI after establishing its acquisition scope and rights. Candidate URLs are review leads. A source owner can disable an origin immediately. Automatic publication is a per-source setting and requires validated evidence and a calibrated corpus.

Brave is off by default. Opt in only after confirming account eligibility, budget and permission to retain search-result URLs. Set `BRAVE_ENABLED=1`, `BRAVE_STORAGE_AUTHORIZED=1`, `BRAVE_SEARCH_API_KEY`, and a positive `BRAVE_DAILY_REQUEST_LIMIT`. The built-in cap is 50 requests per Tehran day. RSS, sitemap and HTML discovery need no provider credentials. [Source policy](docs/source-policy.md)

## What to verify

The native test suite exercises a controlled end-to-end trace on a disposable PostgreSQL database. Fixtures use reserved example domains. Check the [verification manifest](artifacts/live-verification/manifest.json) for live probes, browser results and the remaining gates. [Architecture](docs/architecture.md)
