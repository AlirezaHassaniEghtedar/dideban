---
name: pipeline-reliability
description: Verify durable job claims, retries, worker recovery, and reprocessing of Dideban notices.
---

Start with a cycle, job ID, or reported pipeline failure. Reproduce on a disposable database. Compare UTC slots and lease owners and inspect durable attempts and errors. Simulate lease expiry, verify that the old claim cannot publish, and check canonical opportunity count after reprocessing. On ambiguous paid requests, account for the request and avoid automatic retries. See [runbook](../../runbook.md).
