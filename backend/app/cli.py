import argparse
import json
import os
from datetime import date, datetime

from .config import validate_environment
from .pipeline import TEHRAN, engine, execute, loop, migrate, schedule
from .sources import Source, save_source, source_settings_audit


def add_source(db, args):
    source = Source(entry_url=args.entry, allowed_path_prefixes=args.prefix or ["/"],
                    organization=args.organization, policy_url=args.policy_url, policy_notes=args.policy_notes,
                    reviewed_until=args.reviewed_until, primary_source=args.primary,
                    enabled=True, policy_status="approved", auto_publish=args.auto_publish,
                    interval_seconds=args.interval, delay_seconds=args.delay)
    with db.begin() as conn:
        result = save_source(conn, source)
    print(json.dumps({"id": result, "host": source.host}))


def main():
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="mode", required=True)
    for name in ("migrate", "beat", "worker", "schedule-once", "candidates", "check-config"):
        sub.add_parser(name)
    health = sub.add_parser("check-health")
    health.add_argument("service", choices=("worker", "beat"))
    source = sub.add_parser("source")
    source.add_argument("--entry", required=True)
    source.add_argument("--prefix", action="append", help="Allowed path; repeat for more than one path")
    source.add_argument("--organization", required=True)
    source.add_argument("--policy-url", required=True)
    source.add_argument("--policy-notes", required=True)
    source.add_argument("--reviewed-until", type=date.fromisoformat, required=True)
    source.add_argument("--primary", action="store_true")
    source.add_argument("--auto-publish", action="store_true")
    source.add_argument("--interval", type=int, default=1800)
    source.add_argument("--delay", type=int, default=2)
    status = sub.add_parser("set-source-status")
    status.add_argument("host")
    status.add_argument("status", choices=("enabled", "disabled"))
    status.add_argument("--reason", default="Operator changed source status via CLI")
    args = parser.parse_args()
    if args.mode == "check-config":
        validate_environment()
        return
    if args.mode == "migrate" and os.getenv("DIDEBAN_VALIDATE_ENV") == "1":
        validate_environment()
    db = engine()
    try:
        if args.mode == "migrate":
            migrate(db, bootstrap=True)
        elif args.mode == "schedule-once":
            print(json.dumps({"created": schedule(db)}))
        elif args.mode == "source":
            add_source(db, args)
        elif args.mode == "set-source-status":
            with db.begin() as conn:
                row = execute(conn, "SELECT * FROM sources WHERE host=:host FOR UPDATE",
                              host=args.host).mappings().one_or_none()
                if row is None:
                    raise SystemExit("Source does not exist")
                enabled = args.status == "enabled"
                if enabled and (row["policy_status"] != "approved"
                                or row["reviewed_until"] < datetime.now(TEHRAN).date()):
                    raise SystemExit("A current publisher policy review is required")
                try:
                    source_settings_audit(conn, row, enabled, row["auto_publish"], args.reason)
                except ValueError as error:
                    raise SystemExit(str(error)) from None
        elif args.mode == "candidates":
            with db.connect() as conn:
                rows = execute(conn, """
                    SELECT c.* FROM candidates c
                    WHERE NOT EXISTS (SELECT 1 FROM sources s WHERE split_part(c.url,'/',3)=s.host)
                    ORDER BY discovered_at DESC LIMIT 100
                """).mappings()
                print(json.dumps(list(map(dict, rows)), default=str))
        elif args.mode == "check-health":
            with db.connect() as conn:
                recent = execute(conn, """
                    SELECT last_seen > now()-:age * interval '1 second'
                    FROM service_heartbeats WHERE service=:service
                """, age=360 if args.service == "worker" else 25, service=args.service).scalar()
                if not recent:
                    raise SystemExit(f"{args.service} heartbeat missing or stale")
        else:
            loop(db, args.mode)
    finally:
        db.dispose()


if __name__ == "__main__":
    main()
