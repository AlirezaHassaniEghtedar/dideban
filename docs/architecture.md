# Architecture and release sequence

```mermaid
flowchart LR
    Provider[Search provider] --> Candidate[Candidate URL and provenance]
    Index[Approved feed sitemap or index] --> Candidate
    Candidate --> Policy[Source policy review]
    Policy --> Jobs[(PostgreSQL cycles and jobs)]
    Jobs --> Fetch[Bounded HTTPS acquisition]
    Fetch --> Document[(Document versions)]
    Document --> Extract[Persian rules and evidence]
    Extract --> Publish[(Published opportunities and review)]
    Publish --> API[Public and admin API]
```

## Initial decisions

- Keep source permission and discovery distinct. Only a reviewed origin/path can generate fetch jobs. Search uses one explicitly enabled Brave adapter with a database-backed daily request cap.
- Start with one canonical URL and version lineage per notice. Cross-URL corroboration requires review until evaluated against Persian examples.
- Use a PostgreSQL-backed polling worker and scheduler in this increment. A transactional queue can run on the available native PostgreSQL footprint and avoids a second source of job truth. Celery and Redis routing remain deferred and require a measured operational case.
- Begin with server-rendered FastAPI pages to make the data flow testable in the same native environment. A separate Next.js app remains pending.

## Threat model

Untrusted inputs include search URLs, redirects, XML, PDF, notices and admin submissions. Bind socket connections to inspected public addresses, verify TLS using the original host, scope same-origin requests to approved paths and re-evaluate redirects. Enforce XML protections and byte limits. Do not send document content to a model. Render only escaped text. Use a server-side authorization boundary for mutation and keep the admin interface private. Before public deployment, verify resource limits, authentication, audit, retention, backup and recovery.

## Sequence and test plan

Record feasibility and source policy evidence, then verify cycles, retries, parser bounds and extraction with deterministic tests in a disposable environment. Run approved live discovery and calibrate extraction on a held-out corpus before enabling automatic publication per source. Validate the public API and browser experience before opening the service. Profile matching, notifications, performance, resilience and deployment follow the verified MVP.
