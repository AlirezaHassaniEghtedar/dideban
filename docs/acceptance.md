# Acceptance record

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
