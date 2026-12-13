# ADR 001 — First runnable stack

## Context

The Windows workspace was empty and had Python and PostgreSQL but no Docker executable. The acquisition gate was blocked. The brief permits deviations from its proposed baseline when documented and justified.

## Decision

Use a Python modular monolith with PostgreSQL service boundaries. FastAPI serves API and initial Persian HTML. A database-backed scheduler and worker drive durable jobs. Use the same path for Windows native tests and the Linux Compose specification.

## Consequences

The native integration trace can exercise durable acquisition, extraction and presentation with one database and no broker. The scheduler is single-instance in Compose with database slot uniqueness. The worker has an advisory lock, so it processes acquisitions serially. This reduces concurrent fetch load and limits throughput. The current migration bootstrap uses replayable SQL. Alembic revisions, separate database access roles, Celery/Redis routing and a Next.js frontend remain open decisions for follow-up implementation. Revisit process isolation and throughput with a licensed corpus and measured queue lag.
