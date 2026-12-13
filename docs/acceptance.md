# Acceptance record

## Source and empty-state follow-up — 2026-12-13

| Gate | Status | Evidence |
| --- | --- | --- |
| Direct source research | PASS for diagnostics | 12 robots-checked targets were investigated. Seven robots files returned HTTP 200, five target pages returned HTTP 200, one 403 and one 404. Four other probes timed out at robots and one failed TLS before the page. [Source research](../artifacts/source-research.json) |
| Relevant primary publisher enabled | BLOCKED | The reachable government and news feeds contained zero recruitment-like links in the samples. An old secondary report parsed as amriyeh but its publisher terms exclude automated collection. The science and ICT recruitment portals returned robots timeout and TLS error respectively. |
| Real corpus and extraction benchmark | BLOCKED | `score_corpus.py artifacts/benchmark/corpus.json .local/captures` reported `insufficient_distinct_labelled_documents`, sample size 0 of 30. The fetched secondary report was inspected as historical metadata. Its deadline wording prompted a synthetic regression test. No raw publisher capture was retained. |
| Catalog refresh, settings, and public state | PASS | `python -m ruff check backend scripts/verify` reported `All checks passed!`. With a fresh native PostgreSQL fixture database, `python -m pytest -q` reported `22 passed, 8 subtests passed`. Coverage includes audited flag overrides, deadline evidence, exclusion from the active count, and database-derived empty reasons. |
| Disposable live cycle | BLOCKED | `e2e_live.py --live --database dideban_live_smoke_followup` ran migrations and one schedule invocation at `2026-12-13T19:00:25.688048+00:00`. Twelve catalog sources were loaded, all disabled. Jobs 0, documents 0, published 0, date review 0, review 0, irrelevant 0. The worker found no work. |
| Docker Compose | BLOCKED | `powershell -NoProfile -File scripts/verify/compose_smoke.ps1` returned `BLOCKED: Docker executable is unavailable.` [Owner commands](runbook.md) |
| Browser home and admin | PASS for empty state | `python scripts/verify/browser.py` on the native stack verified empty-state RTL at 360, 390, 768, 1024 and 1440 px, authenticated admin, and zero captured console or network errors. A real-data screenshot remains blocked by the live publication gate. [Browser report](../artifacts/browser-followup/report.json) |

Digiato's published terms specifically bar automated or semi-automated data collection. The diagnostic record captures a one-off analysis before that restriction was identified. Repeat probes and startup crawling exclude this source. [Publisher terms](https://digiato.com/terms-of-use)

## Repair verification — 2026-12-13, Asia/Tehran

| Gate | Status | Evidence |
| --- | --- | --- |
| Regression reproduction | FAIL before fixes | On the original code, the added regression cases produced four failures and four errors. The PostgreSQL scheduler queued two of four jittered slots. |
| Native backend and PostgreSQL | PASS | `python -m pytest -q` on a disposable PostgreSQL 17 database reported **18 passed, 8 subtests passed**. It covers four of four jittered slots, lease recovery, retry cooldown, source scope edits, moderation and public API. |
| TLS fetch harness | PASS | Real local HTTPS using a temporary OpenSSL certificate trusted only by the test. The check exercised missing robots, a same-origin redirect, gzip and the decoded-size cap. DNS lookup was stubbed to the local fixture. |
| Lint and browser | PASS | `python -m ruff check backend scripts/verify` reported `All checks passed!`. Chromium checked public RTL at 360, 390, 768, 1024 and 1440 px and authenticated admin at 1440 px, with zero captured errors. [Browser report](../artifacts/browser/report.json) |
| Native backup and restore | PASS | The new PowerShell scripts restored into a fresh PostgreSQL database. Returned counts were `2\|1\|2` for sources, opportunities and moderation records, respectively. These are fixture rows. |
| Wheel locks | PASS | `pip install --target … --platform … --require-hashes` installed all 23 Linux wheels separately for AMD64 and ARM64. This verifies hashes and wheel resolution on Windows. Linux execution and image builds remain unverified. The previous Windows hash lock remains in use. |
| Live connection and feed probes | PASS | Four of five robots endpoints returned HTTP 200. Two robots-checked feeds returned HTTP 200 and yielded 31 and 100 distinct links, respectively. The second count reached the parser cap. These probes stored response metadata only. |
| Five-host approved live smoke and publication | BLOCKED | `live_smoke.py --live` returned `fewer_than_five_reviewed_sources` and exit 2. The catalog has five disabled leads, zero fully reviewed hosts, zero persisted live notice documents, zero live review items and zero published live opportunities. Publisher authorization for ongoing acquisition and evidence retention is outstanding. |
| Labelled real corpus | BLOCKED | `score_corpus.py artifacts/benchmark/corpus.json .local/captures` returned `fewer_than_50_distinct_labelled_documents` and exit 2. This run has zero independently labelled permitted documents. |
| Compose readiness and crawl | BLOCKED | `docker compose version` returned `CommandNotFoundException`. The Compose smoke script returned `BLOCKED: Docker executable is unavailable.` |
| Paid provider calls | NOT RUN | Brave and Tavily remained disabled. No API calls were made and no paid costs were incurred. |
| Full security and scheduler cadence | NOT RUN | The defensive tests are controlled. The slow-body and DNS-rebinding scenarios and two real half-hour invocations remain unverified. |

The [repair manifest](../artifacts/live-verification/repair-2026-12-13.json) records HTTP timestamps, response hashes and blockers. The remaining product work includes authorized live acquisition, optical character recognition, calibrated cross-format deduplication and deployment security checks.

## Baseline verification — 2026-12-12

Recorded on 2026-12-12 in Asia/Tehran. The [manifest](../artifacts/live-verification/manifest.json) lists commands, timestamps and evidence. Release gates below carry their own status.

| Criterion | Status | Observed outcome |
| --- | --- | --- |
| Phase 0 RSS discovery spike | PASS | One robots-checked ISNA science RSS response, HTTP 200, 31 distinct parsed links, SHA-256 retained. The probe did not follow feed links. |
| Live discovery coverage | BLOCKED | Zero qualified unseeded registrable domains and zero production publisher documents. The live sample covered one feed. Publisher acquisition and storage review, Brave authorization and credentials are open. |
| Live publication | BLOCKED | Zero verified active notices and zero live archived notices. A controlled fixture reached the DB, API and Persian detail page. No source was onboarded into the public catalog. |
| Extraction quality | BLOCKED | The [query set](../artifacts/benchmark/queries.json) has 50 frozen, unlabelled queries. No permitted 50-document corpus or paid benchmark results. Precision, recall, false merges and Persian PDF accuracy remain unmeasured. |
| Native scheduling and retries | PASS for controlled trace | Duplicate-cycle suppression, one due source, expired lease recovery, stale owner rejection, per-host retry/cooldown, fixture publication and version-checked moderation. |
| Scheduler wall-clock cadence | NOT RUN | The native scheduler created the 13:30 Tehran slot at 13:30:03. The worker recorded a heartbeat at 13:30:13. Two invocations 30 minutes apart remain unobserved. |
| Controlled resilience | PASS for limited scope | Native PostgreSQL persisted fixture data across a stop and start. The restore into a separate database contained one opportunity, two documents, three jobs and two moderation records. Redis, broker and container restart tests remain open. |
| Security release gate | NOT RUN | Tests exercised private-address rejection, robots matching, token protection and bounded fixture parsing. Dependency vulnerability review, access roles, resource exhaustion, redirect and DNS-rebinding suites remain incomplete. |
| Chromium empty-state UI | PASS for limited scope | Real browser at 360, 390, 768, 1024 and 1440 px. RTL, no horizontal overflow, keyboard skip link and filter URL state verified. Zero captured console or request errors. [Browser report](../artifacts/browser/report.json) |
| Compose reproducibility | BLOCKED | Docker and Compose v2 unavailable. Native Python 3.13 and PostgreSQL path ran, with hash-pinned Windows dependencies. Linux wheel hashes were resolved. Image builds and cold-start services remain unverified. |

No provider was called and no paid requests were made. The current app is a runnable native foundation with public search, archive, source evidence and basic admin APIs. Remaining product work includes detailed facets, reader correction reports, a browser admin console, multilingual fuzzy deduplication, per-role authentication, accounts, notifications, CI and VPS rollout. The repo uses FastAPI-rendered pages, replayable PostgreSQL SQL and a DB-backed worker/scheduler as recorded in [ADR 001](adr/001-native-first.md).
