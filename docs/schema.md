# Data schema and invariants

| Relation | Purpose |
| --- | --- |
| `sources` | One approved configuration per exact host, with path scope, policy end date, cadence and cooldown. |
| `cycles` | One record per UTC half-hour slot, created in the enqueue transaction. |
| `jobs` | Unique by slot, original target and kind. Stores lease owner, deadline, attempts, next retry and error code. |
| `candidates` | A URL and its discovery route and parent. Unknown hosts remain here until policy review. |
| `workers` and `search_usage` | Durable heartbeat and daily reserved provider calls. |
| `documents` | Response metadata and SHA-256 by final URL, body and parser version. Raw bodies have zero retention in this increment. |
| `assessments` | Per-job outcome and short evidence, including irrelevant and duplicate determinations. |
| `moderation` | Date, reason and document version for a manual approval, rejection or retraction. |
| `opportunities` | Unique canonical URL and stable UUID. Current document, evidence and publication state. |

Jobs are claimed with row locks. Reclaimed jobs acquire a new owner. Publication and the terminal job update occur in one transaction after rechecking the lease and source policy. Exact same-URL document versions reuse their document identifier. Cross-URL fuzzy merges and opportunity split/merge history remain pending. Active, expired and stale display states derive from the evidence date in Tehran, recent checks and the source's current policy.
