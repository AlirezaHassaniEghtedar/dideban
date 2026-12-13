import argparse
from datetime import date
import json
from urllib.parse import urlsplit

from .net import canonical, in_scope
from .pipeline import engine, execute, loop, migrate, schedule


def add_source(db, args):
    target = canonical(args.entry)
    host = urlsplit(target).hostname
    prefix = urlsplit(canonical(f"https://{host}{args.prefix}")).path
    if not args.prefix.startswith("/") or "?" in args.prefix or "#" in args.prefix:
        raise SystemExit("Provide an absolute path prefix")
    if not in_scope(target, host, prefix):
        raise SystemExit("The entry is outside the approved path")
    if args.auto_publish and not args.primary:
        raise SystemExit("Automatic publication requires a primary source")
    with db.begin() as conn:
        result = execute(conn, """
            INSERT INTO sources(host,entry_url,path_prefix,organization,policy_url,policy_notes,
               reviewed_until,primary_source,auto_publish,interval_seconds,delay_seconds)
            VALUES (:host,:target,:prefix,:org,:policy,:notes,:until,:primary,:publish,:interval,:delay)
            ON CONFLICT(host) DO UPDATE SET entry_url=excluded.entry_url,
               path_prefix=excluded.path_prefix,organization=excluded.organization,policy_url=excluded.policy_url,
               policy_notes=excluded.policy_notes,reviewed_until=excluded.reviewed_until,
               primary_source=excluded.primary_source,auto_publish=excluded.auto_publish,
               interval_seconds=excluded.interval_seconds,delay_seconds=excluded.delay_seconds,
               next_due=now()
            RETURNING id
        """, host=host, target=target, prefix=prefix, org=args.organization,
            policy=canonical(args.policy_url), notes=args.policy_notes, until=args.reviewed_until,
            primary=args.primary, publish=args.auto_publish, interval=args.interval, delay=args.delay).scalar()
    print(json.dumps({"id": result, "host": host}))


def main():
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="mode", required=True)
    for name in ("migrate", "beat", "worker", "schedule-once", "candidates"):
        sub.add_parser(name)
    source = sub.add_parser("source")
    source.add_argument("--entry", required=True)
    source.add_argument("--prefix", required=True)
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
    args = parser.parse_args()
    db = engine()
    try:
        if args.mode == "migrate":
            migrate(db)
        elif args.mode == "schedule-once":
            print(json.dumps({"created": schedule(db)}))
        elif args.mode == "source":
            add_source(db, args)
        elif args.mode == "set-source-status":
            with db.begin() as conn:
                changed = execute(conn, """
                    UPDATE sources SET enabled=:enabled WHERE host=:host RETURNING id
                """, enabled=args.status == "enabled", host=args.host).scalar()
            if not changed:
                raise SystemExit("Source does not exist")
        elif args.mode == "candidates":
            with db.connect() as conn:
                rows = execute(conn, """
                    SELECT c.* FROM candidates c
                    WHERE NOT EXISTS (SELECT 1 FROM sources s WHERE split_part(c.url,'/',3)=s.host)
                    ORDER BY discovered_at DESC LIMIT 100
                """).mappings()
                print(json.dumps(list(map(dict, rows)), default=str))
        else:
            loop(db, args.mode)
    finally:
        db.dispose()


if __name__ == "__main__":
    main()
