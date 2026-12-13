import json
import os
import signal
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from threading import Event
from urllib.parse import unquote, urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from .discovery import Brave, Query, Tavily, plan
from .net import FetchError, fetch, robots_for, source_scope
from .processing import assess, document, normalize
from .sources import Source, save_source

TEHRAN = ZoneInfo("Asia/Tehran")


def engine():
    return create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True, hide_parameters=True,
                         connect_args={"client_encoding": "utf8", "connect_timeout": 5})


def execute(conn, sql, **params):
    return conn.execute(text(sql), params)


def catalog_entries():
    path = Path(os.getenv("DIDEBAN_SOURCE_CATALOG", "sources/catalog.json"))
    catalog = json.loads(path.read_text(encoding="utf-8"))
    if catalog.get("version") != 1:
        raise ValueError("Unsupported source catalog version")
    return [Source.model_validate(item) for item in catalog["entries"]]


def migrate(db, *, bootstrap=False):
    with db.begin() as conn:
        execute(conn, "SELECT pg_advisory_xact_lock(5511091)")
        conn.exec_driver_sql(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        if bootstrap:
            for source in catalog_entries():
                save_source(conn, source, bootstrap=True)


PROVIDERS = {"brave": Brave, "tavily": Tavily}


def search_budget(provider="brave"):
    name = provider.upper()
    if os.getenv(f"{name}_ENABLED") != "1" or os.getenv(f"{name}_STORAGE_AUTHORIZED") != "1":
        return 0
    if not os.getenv(f"{name}_SEARCH_API_KEY") or not os.getenv("DIDEBAN_CRAWLER_CONTACT"):
        return 0
    try:
        return min(50, max(0, int(os.getenv(f"{name}_DAILY_REQUEST_LIMIT", "0"))))
    except ValueError:
        return 0


def schedule(db, now=None, *, beat=False):
    now = now or datetime.now(timezone.utc)
    slot = datetime.fromtimestamp(int(now.timestamp()) // 1800 * 1800, timezone.utc)
    with db.begin() as conn:
        execute(conn, "SELECT pg_advisory_xact_lock(5511093)")
        created = execute(conn, """
            INSERT INTO cycles (slot) VALUES (:slot)
            ON CONFLICT DO NOTHING RETURNING slot
        """, slot=slot).scalar() is not None
        if beat:
            heartbeat(conn, "beat")
        due = execute(conn, """
            SELECT id, entry_url, interval_seconds FROM sources s
            WHERE enabled AND policy_status='approved' AND reviewed_until >= :day AND next_due <= :now
            AND (cooldown_until IS NULL OR cooldown_until <= :now)
            AND NOT EXISTS (
                SELECT 1 FROM jobs j WHERE j.source_id=s.id AND j.state IN ('queued','running')
            )
            AND NOT EXISTS (
                SELECT 1 FROM jobs j WHERE j.source_id=s.id AND j.slot=:slot AND j.kind='index'
            )
            ORDER BY next_due, id LIMIT 30 FOR UPDATE
        """, now=now, slot=slot, day=now.astimezone(TEHRAN).date()).mappings().all()
        for source in due:
            execute(conn, """
                INSERT INTO jobs(slot, source_id, target, kind)
                VALUES (:slot, :source_id, :target, 'index')
            """, slot=slot, source_id=source["id"], target=source["entry_url"])
            execute(conn, """
                UPDATE sources SET next_due=:slot + interval_seconds * interval '1 second'
                WHERE id=:id
            """, slot=slot, id=source["id"])
            execute(conn, """
                INSERT INTO jobs(slot,source_id,target,kind)
                SELECT :slot,source_id,url,'notice'
                FROM opportunities
                WHERE source_id=:id AND ((state='published' AND deadline >= :day) OR state='date_review')
                  AND checked_at <= :now - interval '12 hours'
                ORDER BY checked_at, id LIMIT 6
                ON CONFLICT DO NOTHING
            """, slot=slot, id=source["id"], day=now.astimezone(TEHRAN).date(), now=now)
        for provider in PROVIDERS:
            if not search_budget(provider):
                continue
            queries = plan(slot.astimezone(TEHRAN).date())
            query = queries[int(slot.timestamp()) // 1800 % len(queries)]
            execute(conn, """
                INSERT INTO jobs(slot,target,kind) VALUES (:slot,:query,'search') ON CONFLICT DO NOTHING
            """,
                    slot=slot, query=f"{provider}:{query}")
    return created


def heartbeat(conn, service):
    execute(conn, """
        INSERT INTO service_heartbeats (service) VALUES (:service)
        ON CONFLICT(service) DO UPDATE SET last_seen=now()
    """, service=service)


def claim(db, worker):
    with db.begin() as conn:
        heartbeat(conn, "worker")
        execute(conn, """
            INSERT INTO workers (id,last_seen) VALUES (:worker,now())
            ON CONFLICT (id) DO UPDATE SET last_seen=excluded.last_seen
        """, worker=worker)
        execute(conn, """
            UPDATE jobs SET state='failed', last_error='lease_expired', completed_at=now(),
                lease_owner=NULL, lease_until=NULL
            WHERE state='running' AND lease_until < now() AND attempts >= 3
        """)
        return execute(conn, """
            WITH ready AS (
                SELECT j.id FROM jobs j WHERE ((state='queued' AND available_at <= now())
                    OR (state='running' AND lease_until < now() AND attempts < 3))
                AND NOT EXISTS (
                    SELECT 1 FROM sources s WHERE s.id=j.source_id AND s.cooldown_until>now()
                )
                ORDER BY available_at,j.id FOR UPDATE SKIP LOCKED LIMIT 1
            )
            UPDATE jobs j SET state='running', attempts=attempts+1, lease_owner=:worker,
                lease_until=now()+interval '5 minutes'
            FROM ready WHERE j.id=ready.id RETURNING j.*
        """, worker=worker).mappings().one_or_none()


def finish(conn, job, state="done", error=None, delay=0):
    execute(conn, """
        UPDATE jobs SET state=:state, last_error=:error, lease_owner=NULL, lease_until=NULL,
            completed_at=CASE WHEN :state='queued' THEN NULL ELSE now() END,
            available_at=now()+:delay * interval '1 second'
        WHERE id=:id AND lease_owner=:worker
    """, state=state, error=error, delay=delay, id=job["id"], worker=job["lease_owner"])


def active_lease(conn, job):
    return execute(conn, """
        SELECT id FROM jobs WHERE id=:id AND lease_owner=:worker
        AND lease_until>now() FOR UPDATE
    """, id=job["id"], worker=job["lease_owner"]).scalar()


def save_candidate(conn, target, route, parent, rank):
    url = urlsplit(target)
    path = normalize(unquote(url.path))
    score = 2 * url.hostname.endswith((".ac.ir", ".gov.ir", ".org.ir"))
    score += url.path.lower().endswith(".pdf")
    score += 3 * any(word in path for word in ("امریه", "کسری", "جایگزین", "سرباز", "amriye"))
    execute(conn, """
        INSERT INTO candidates(url,route,parent,rank,score) VALUES (:url,:route,:parent,:rank,:score)
        ON CONFLICT DO NOTHING
    """, url=target, route=route, parent=parent, rank=rank, score=score)


def provider_search(db, query, agent, provider="brave"):
    budget = search_budget(provider)
    if not budget:
        raise FetchError("provider_not_configured")
    # Reserve before the HTTP request. An uncertain response still consumes budget.
    with db.begin() as conn:
        reserved = execute(conn, """
            INSERT INTO search_usage(day,provider,calls) VALUES (:day,:provider,1)
            ON CONFLICT (day,provider) DO UPDATE SET calls=search_usage.calls+1
            WHERE search_usage.calls < :budget RETURNING calls
        """, day=datetime.now(TEHRAN).date(), budget=budget, provider=provider).scalar()
    if not reserved:
        raise FetchError("provider_budget")
    adapter = PROVIDERS[provider](os.environ[f"{provider.upper()}_SEARCH_API_KEY"], agent)
    return adapter.search(Query(query))


def source_for_job(db, job):
    with db.begin() as conn:
        source = execute(conn, """
            UPDATE sources SET last_attempt=now()
            WHERE id=:id AND enabled AND policy_status='approved' AND reviewed_until >= :day RETURNING *
        """, id=job["source_id"], day=datetime.now(TEHRAN).date()).mappings().one_or_none()
    if not source:
        raise FetchError("source_unavailable")
    return source


def cached_robots(db, host, agent, delay):
    # The product token, rather than the operator's contact, identifies the rule group.
    product = agent.partition("/")[0].lower()
    with db.connect() as conn:
        found = execute(conn, """
            SELECT rules FROM robots_cache WHERE host=:host AND agent=:agent AND expires_at>now()
        """, host=host, agent=product).scalar()
    if found is not None:
        return found
    rules = robots_for(host, agent, delay)
    with db.begin() as conn:
        execute(conn, """
            INSERT INTO robots_cache(host,agent,rules,expires_at)
            VALUES (:host,:agent,CAST(:rules AS jsonb),now()+interval '24 hours')
            ON CONFLICT(host,agent) DO UPDATE SET rules=excluded.rules,expires_at=excluded.expires_at
        """, host=host, agent=product, rules=json.dumps(rules))
    return rules


def persist(conn, job, source, final, media_type, body, fetched_at, title, lines, urls, route):
    live_source = execute(conn, "SELECT * FROM sources WHERE id=:id FOR UPDATE",
                          id=source["id"]).mappings().one()
    policy_keys = {"enabled", "policy_status", "path_prefix", "allowed_path_prefixes", "reviewed_until", "policy_url", "policy_notes",
                   "primary_source", "auto_publish", "organization", "delay_seconds"}
    if not live_source["enabled"] or live_source["reviewed_until"] < fetched_at.astimezone(TEHRAN).date() or any(
        live_source[key] != source[key] for key in policy_keys
    ):
        raise FetchError("source_policy_changed")
    digest = sha256(body).hexdigest()
    doc_id = execute(conn, """
        INSERT INTO documents(source_id,job_id,original_url,final_url,sha256,media_type,
            fetched_at,first_fetched_at,parser_version)
        VALUES (:source,:job,:original,:final,:sha,:media,:time,:time,1)
        ON CONFLICT (final_url,sha256,parser_version) DO UPDATE SET fetched_at=excluded.fetched_at
        RETURNING id
    """, source=source["id"], job=job["id"], original=job["target"], final=final,
        sha=digest, media=media_type, time=fetched_at).scalar_one()
    for rank, url in enumerate(urls, start=1):
        if url == final:
            continue
        save_candidate(conn, url, route, final, rank)
        can_follow = job["kind"] == "index" and (route != "sitemap-index" or job["depth"] < 2)
        if can_follow and source_scope(url, source):
            # Bound each cycle independently of how many links the index contains.
            execute(conn, """
                INSERT INTO jobs(slot,source_id,target,kind,depth)
                SELECT :slot,:source,:url,:kind,:depth
                WHERE NOT EXISTS (
                    SELECT 1 FROM jobs WHERE slot=:slot AND source_id=:source AND kind=:kind
                    OFFSET 12
                ) AND NOT EXISTS (
                    SELECT 1 FROM jobs WHERE source_id=:source AND target=:url
                    AND state IN ('queued','running')
                ) ON CONFLICT DO NOTHING
            """, slot=job["slot"], source=source["id"], url=url,
                kind="index" if route == "sitemap-index" else "notice", depth=min(job["depth"]+1, 2))
    rating = assess(title, lines, html=media_type == "text/html",
                    primary=source["primary_source"], auto_publish=source["auto_publish"])
    state = "date_review" if rating.public_date_review else rating.decision
    decision = state
    if rating.category:
        same_body = execute(conn, """
            SELECT o.id FROM opportunities o JOIN documents d ON d.id=o.document_id
            WHERE o.source_id=:source AND o.url<>:url AND d.sha256=:sha
                AND NOT EXISTS (SELECT 1 FROM opportunities WHERE url=:url)
            ORDER BY o.checked_at,o.id LIMIT 1
        """, source=source["id"], url=final, sha=digest).scalar()
        same_document = execute(conn, """
            SELECT state FROM opportunities WHERE document_id=:doc AND url=:url
        """, doc=doc_id, url=final).scalar()
        if same_body or (same_document == state and state in {"published", "date_review"}):
            decision = "duplicate"
        opportunity_id = same_body or execute(conn, """
            INSERT INTO opportunities (id,url,source_id,document_id,category,title,search_text,
                deadline,evidence,state,checked_at)
            VALUES (:id,:url,:source,:doc,:category,:title,:search_text,
                :deadline,CAST(:evidence AS jsonb),:state,:checked)
            ON CONFLICT(url) DO UPDATE SET document_id=excluded.document_id,
                category=excluded.category,title=excluded.title,search_text=excluded.search_text,
                deadline=excluded.deadline,evidence=excluded.evidence,checked_at=excluded.checked_at,
                recheck_needed=false,
                state=CASE
                  WHEN opportunities.state='retracted' THEN 'retracted'
                  WHEN opportunities.state='published' AND opportunities.document_id=excluded.document_id
                    AND EXISTS (
                        SELECT 1 FROM moderation m
                        WHERE m.opportunity_id=opportunities.id
                          AND m.document_id=excluded.document_id AND m.decision='approve'
                    ) THEN 'published'
                  ELSE excluded.state END
            RETURNING id
        """, id=uuid4(), url=final, source=source["id"], doc=doc_id, category=rating.category,
            title=title, search_text=normalize(title + " " + source["organization"]),
            deadline=rating.deadline, evidence=json.dumps(rating.evidence),
            state=state, checked=fetched_at).scalar_one()
        if not same_body:
            execute(conn, """
                UPDATE opportunities SET deadline_precision=:precision,fields=CAST(:fields AS jsonb)
                WHERE id=:id
            """, precision=rating.deadline_precision, fields=json.dumps(rating.fields), id=opportunity_id)
        execute(conn, """
            INSERT INTO opportunity_observations (opportunity_id,document_id,observed_at)
            VALUES (:id,:doc,:observed)
            ON CONFLICT(opportunity_id,document_id) DO UPDATE SET observed_at=excluded.observed_at
        """, id=opportunity_id, doc=doc_id, observed=fetched_at)
    else:
        execute(conn, "UPDATE opportunities SET state='review' WHERE url=:url AND state IN ('published','date_review')",
                url=final)
    execute(conn, """
        INSERT INTO assessments(job_id,document_id,decision,evidence)
        VALUES (:job,:doc,:decision,CAST(:evidence AS jsonb))
    """, job=job["id"], doc=doc_id, decision=decision, evidence=json.dumps(rating.evidence))
    execute(conn, "UPDATE sources SET last_success=:time WHERE id=:id",
            time=fetched_at, id=source["id"])


def process(db, job):
    try:
        contact = os.getenv("DIDEBAN_CRAWLER_CONTACT", "")
        if not contact:
            raise FetchError("crawler_contact_required")
        agent = f"Dideban/0.1 ({contact})"
        if job["kind"] == "search":
            provider, _, query = job["target"].partition(":")
            if provider not in PROVIDERS:
                provider, query = "brave", job["target"]
            ranked = provider_search(db, query, agent, provider)
            with db.begin() as conn:
                if not active_lease(conn, job):
                    return
                for rank, target in ranked:
                    save_candidate(conn, target, provider, query, rank)
                finish(conn, job)
            return
        source = source_for_job(db, job)
        final, headers, body = fetch(job["target"], source, agent,
                                     rules_for=lambda *args: cached_robots(db, *args))
        fetched_at = datetime.now(timezone.utc)
        media_type = headers.get("content-type", "").split(";", 1)[0].lower().strip()
        title, lines, urls, route = document(final, media_type, body)
        with db.begin() as conn:
            if active_lease(conn, job):
                persist(conn, job, source, final, media_type, body, fetched_at, title, lines, urls, route)
                finish(conn, job)
    except Exception as exc:
        code = exc.code if isinstance(exc, FetchError) else "processing_" + type(exc).__name__
        retry = isinstance(exc, FetchError) and exc.retryable and job["kind"] != "search" and job["attempts"] < 3
        with db.begin() as conn:
            if job["kind"] != "search" and active_lease(conn, job):
                execute(conn, """
                    UPDATE opportunities o SET recheck_needed=true FROM documents d
                    WHERE o.document_id=d.id AND (o.url=:url OR d.original_url=:url)
                """, url=job["target"])
                if isinstance(exc, FetchError) and (exc.code.endswith("http_429") or exc.retry_after):
                    execute(conn, """
                        UPDATE sources SET cooldown_until=greatest(
                            cooldown_until,now()+:delay * interval '1 second'
                        ) WHERE id=:source
                    """, delay=max(60, exc.retry_after), source=job["source_id"])
            finish(conn, job, "queued" if retry else "failed", code,
                   max(60 * 2 ** job["attempts"], exc.retry_after) if retry else 0)
        print(json.dumps({"job_id": job["id"], "source_id": job["source_id"],
                          "stage": job["kind"], "error_code": code, "retry": retry}), flush=True)


def loop(db, mode):
    worker = uuid4()
    stopping = Event()

    def stop(*_):
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopping.is_set():
        try:
            if mode == "beat":
                schedule(db, beat=True)
            else:
                with db.connect() as lock:
                    if not execute(lock, "SELECT pg_try_advisory_lock(5511092)").scalar():
                        raise SystemExit("Another Dideban worker holds the acquisition lock")
                    lock.commit()
                    try:
                        while not stopping.is_set():
                            if job := claim(db, worker):
                                process(db, job)
                            else:
                                stopping.wait(5)
                    finally:
                        if not lock.invalidated:
                            lock.invalidate()  # Closing the session releases the advisory lock.
        except OperationalError:
            print(json.dumps({"stage": mode, "error_code": "database_unavailable"}), flush=True)
        stopping.wait(5)
