# Task ledger

## 2026-12-13 repair

- Reproduced the scheduling, robots, gzip, markup and Persian date regressions.
- Verified the fixes and administrative controls against native PostgreSQL and a synthetic HTTPS origin.
- Verified the dependency locks on both Linux wheel targets and the empty public and admin pages in Chromium.
- Probed five robots endpoints and two feeds. All five catalog entries remain disabled pending publisher review.
- Recorded live publication, corpus and Compose blockers in [acceptance](acceptance.md).

| Milestone | State | Evidence |
| --- | --- | --- |
| Environment and skill inventory | Recorded | [Preflight](preflight.md), [skill audit](skills-audit.md) |
| Live discovery spike | Passed for one feed | ISNA RSS returned 31 distinct links. Multi-domain coverage and full publisher permission remain open. |
| Durable ingestion and publication | Verified with controlled data | Native PostgreSQL trace, lease reclamation, retry, evidence, and API archive checks. Live publication blocked. |
| Product and operations | Partial | Empty RTL site rendered in Chromium at five widths. Native backup and restore verified. Container and operational release gates remain open. See [acceptance](acceptance.md). |
