"""Run one real, opt-in catalog cycle in a fresh, disposable PostgreSQL database."""
import argparse
import json
import os
import re
from datetime import UTC, datetime
from uuid import uuid4

from app.pipeline import claim, engine, execute, migrate, process, schedule
from sqlalchemy.engine import make_url


def run(database):
    url = make_url(os.environ["DATABASE_URL"])
    if database:
        url = url.set(database=database)
    if not re.fullmatch(r"dideban_live_smoke[a-z0-9_]*", url.database or ""):
        raise SystemExit("Use a disposable database whose name starts with dideban_live_smoke")
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
    os.environ["BRAVE_ENABLED"] = os.environ["TAVILY_ENABLED"] = "0"
    if not os.getenv("DIDEBAN_CRAWLER_CONTACT"):
        raise SystemExit("Set DIDEBAN_CRAWLER_CONTACT to a monitored email or HTTPS contact URL")
    db = engine()
    try:
        migrate(db)
        with db.connect() as conn:
            if execute(conn, """
                SELECT EXISTS (SELECT 1 FROM sources) OR EXISTS (SELECT 1 FROM cycles)
            """).scalar():
                raise SystemExit("The smoke database must be fresh")
        migrate(db, bootstrap=True)
        started = datetime.now(UTC)
        schedule(db, started)
        worker = uuid4()
        while job := claim(db, worker):
            process(db, job)
        with db.connect() as conn:
            sources = execute(conn, """
                SELECT s.host,s.enabled,s.last_success,
                       (SELECT count(*) FROM documents WHERE source_id=s.id) AS documents,
                       (SELECT count(*) FROM opportunities WHERE source_id=s.id AND state='published') AS published,
                       (SELECT count(*) FROM opportunities WHERE source_id=s.id AND state='date_review') AS date_review,
                       (SELECT count(*) FROM opportunities WHERE source_id=s.id AND state='review') AS review,
                       (SELECT count(*) FROM assessments a JOIN documents d ON d.id=a.document_id
                        WHERE d.source_id=s.id AND a.decision='irrelevant') AS irrelevant,
                       (SELECT array_agg(DISTINCT last_error) FROM jobs
                        WHERE source_id=s.id AND last_error IS NOT NULL) AS errors
                FROM sources s ORDER BY s.host
            """).mappings().all()
            evidence = execute(conn, """
                SELECT o.url,o.evidence->>'deadline' AS exact_quote,d.sha256
                FROM opportunities o JOIN documents d ON d.id=o.document_id
                WHERE o.state='published' ORDER BY o.checked_at DESC,o.id LIMIT 5
            """).mappings().all()
            job_count = execute(conn, "SELECT count(*) FROM jobs").scalar_one()
        for source in sources:
            row = dict(source)
            errors = row["errors"] or []
            row["document_http_statuses"] = sorted({int(error[5:]) for error in errors
                                                     if re.fullmatch(r"http_\d{3}", error)}
                                                    | ({200} if row["documents"] else set()))
            print(json.dumps(row, default=str))
        for notice in evidence:
            print(json.dumps({"published_evidence": dict(notice)}, ensure_ascii=True))
        published = sum(row["published"] for row in sources)
        status = "BLOCKED" if not job_count else "PASS" if published else "FAIL"
        print(json.dumps({"status": status, "started_at_utc": started.isoformat(), "jobs": job_count,
                          "enabled_sources": sum(row["enabled"] for row in sources),
                          "fetched_sources": sum(bool(row["documents"]) for row in sources),
                          "published": published}))
        return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[status]
    finally:
        db.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--database", help="Use this disposable database on DATABASE_URL's server")
    args = parser.parse_args()
    if not args.live:
        parser.error("Pass --live to opt in to publisher requests")
    raise SystemExit(run(args.database))
