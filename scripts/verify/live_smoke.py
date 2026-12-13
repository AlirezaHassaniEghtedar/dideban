"""Opt-in catalog run in a fresh disposable PostgreSQL database."""
import argparse
import json
import os
from datetime import datetime, timezone
from uuid import uuid4

from app.pipeline import (
    TEHRAN,
    catalog_entries,
    claim,
    engine,
    execute,
    migrate,
    process,
    schedule,
)
from app.sources import save_source
from sqlalchemy.engine import make_url


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Fetch reviewed catalog entries over HTTPS")
    options = parser.parse_args()
    if not options.live:
        parser.error("Pass --live to opt in")
    today = datetime.now(TEHRAN).date()
    sources = catalog_entries()
    enabled = [source for source in sources if source.enabled and source.reviewed_until >= today]
    for source in sources:
        if source not in enabled:
            print(json.dumps({"host": source.host, "status": "SKIPPED", "reason": source.policy_notes}))
    if len(enabled) < 5:
        print(json.dumps({"status": "BLOCKED", "reason": "fewer_than_five_reviewed_sources",
                          "reviewed_hosts": len(enabled), "fetched_hosts": 0}))
        return 2
    if not os.getenv("DIDEBAN_CRAWLER_CONTACT"):
        parser.error("Set DIDEBAN_CRAWLER_CONTACT to your monitored contact")
    if not (make_url(os.environ["DATABASE_URL"]).database or "").startswith("dideban_live_smoke"):
        parser.error("Use a fresh disposable database with a dideban_live_smoke prefix")
    os.environ["BRAVE_ENABLED"] = "0"
    os.environ["TAVILY_ENABLED"] = "0"
    db = engine()
    migrate(db)
    with db.begin() as conn:
        if execute(conn, "SELECT count(*) FROM sources").scalar():
            parser.error("The smoke database must be empty")
        for source in enabled[:5]:
            save_source(conn, source, bootstrap=True)
    slot_time = datetime.now(timezone.utc)
    schedule(db, slot_time)
    worker = uuid4()
    while job := claim(db, worker):
        process(db, job)
    with db.connect() as conn:
        reports = execute(conn, """
            SELECT s.host,s.last_success,
                   (SELECT count(*) FROM documents d WHERE d.source_id=s.id) AS documents,
                   (SELECT count(*) FROM opportunities o WHERE o.source_id=s.id) AS extracted,
                   (SELECT count(*) FROM opportunities o WHERE o.source_id=s.id AND o.state='published') AS published,
                   (SELECT count(*) FROM opportunities o WHERE o.source_id=s.id AND o.state='review') AS review,
                   (SELECT array_agg(DISTINCT j.last_error) FROM jobs j
                    WHERE j.source_id=s.id AND j.last_error IS NOT NULL) AS errors
            FROM sources s ORDER BY s.host
        """).mappings().all()
    for report in reports:
        print(json.dumps(dict(report), default=str))
    fetched = sum(bool(report["last_success"]) for report in reports)
    published = sum(report["published"] for report in reports)
    print(json.dumps({"fetched_hosts": fetched, "published": published, "started_at": slot_time.isoformat()}))
    return 0 if fetched >= 5 and published else 1


if __name__ == "__main__":
    raise SystemExit(main())
