import os
import secrets
from base64 import b64decode
from binascii import Error as Base64Error
from contextlib import asynccontextmanager
from datetime import date, datetime
from html import escape
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import UUID

import jdatetime
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from .net import FetchError, canonical, source_scope
from .pipeline import TEHRAN, engine, execute, search_budget
from .processing import normalize
from .sources import Source, save_source

CATEGORIES = {
    "amriyeh": "امریه",
    "research-reduction": "پروژه کسری خدمت",
    "research-replacement": "پروژه جایگزین خدمت",
    "technology": "سرباز فناور",
    "knowledge-based": "خدمت در شرکت دانش‌بنیان",
}
STATE = {"active": "مهلت باز", "expired": "مهلت گذشته", "stale": "نیازمند بازبینی"}


@asynccontextmanager
async def lifespan(app):
    app.state.db = engine()
    try:
        yield
    finally:
        app.state.db.dispose()


app = FastAPI(title="Dideban", version="0.1.0", lifespan=lifespan)


def day():
    return datetime.now(TEHRAN).date()


SCOPE = """
    o.state='published' AND s.enabled AND s.policy_status='approved' AND s.reviewed_until >= :today
"""
STATUS = """
    CASE WHEN o.deadline < :today THEN 'expired'
        WHEN o.recheck_needed OR o.checked_at < now()-interval '7 days' THEN 'stale'
        ELSE 'active' END
"""
FIELDS = f"""
    o.id,o.url,o.category,o.title,o.deadline,o.evidence,o.checked_at,
    s.organization,d.sha256, d.id AS document_id, o.fields,o.deadline_precision,{STATUS} AS status
"""


class Browse(BaseModel):
    q: str = Field("", max_length=100)
    category: str = Field("", max_length=50)
    organization: str = Field("", max_length=120)
    city: str = Field("", max_length=80)
    province: str = Field("", max_length=80)
    degree: str = Field("", max_length=120)
    major: str = Field("", max_length=120)
    deadline_from: str = Field("", pattern=r"^(?:\d{4}-\d{2}-\d{2})?$")
    deadline_to: str = Field("", pattern=r"^(?:\d{4}-\d{2}-\d{2})?$")
    status: Literal["active", "expired", "stale", "ending", "all"] = "active"
    page: int = Field(1, ge=1, le=500)


def browse(query: Browse):
    try:
        start = date.fromisoformat(query.deadline_from) if query.deadline_from else None
        end = date.fromisoformat(query.deadline_to) if query.deadline_to else None
    except ValueError:
        raise HTTPException(422, "Invalid deadline range") from None
    if start and end and start > end:
        raise HTTPException(422, "Invalid deadline range")
    filters = {
        "today": day(), "q": normalize(query.q), "category": query.category,
        "organization": query.organization, "status": query.status, "offset": (query.page - 1) * 12,
        "city": query.city, "province": query.province, "degree": query.degree, "major": query.major,
        "start": start, "end": end,
    }
    with app.state.db.connect() as conn:
        rows = execute(conn, f"""
            SELECT {FIELDS} FROM opportunities o JOIN sources s ON s.id=o.source_id
            JOIN documents d ON d.id=o.document_id
            WHERE {SCOPE}
              AND (:q='' OR strpos(o.search_text,:q)>0)
              AND (:category='' OR o.category=:category)
              AND (:organization='' OR s.organization=:organization)
              AND (:city='' OR o.fields->>'city'=:city)
              AND (:province='' OR o.fields->>'province'=:province)
              AND (:degree='' OR o.fields->>'degree'=:degree)
              AND (:major='' OR o.fields->>'major'=:major)
              AND (CAST(:start AS date) IS NULL OR o.deadline>=:start)
              AND (CAST(:end AS date) IS NULL OR o.deadline<=:end)
              AND (:status='all' OR ({STATUS})=:status
                   OR (:status='ending' AND ({STATUS})='active' AND o.deadline<=CAST(:today AS date)+7))
            ORDER BY CASE WHEN :status='ending' THEN o.deadline END,
                o.checked_at DESC,o.id LIMIT 13 OFFSET :offset
        """, **filters).mappings().all()
    return {"items": [dict(row) for row in rows[:12]], "page": query.page, "has_next": len(rows) > 12}


def get_opportunity(notice_id):
    with app.state.db.connect() as conn:
        item = execute(conn, f"""
            SELECT {FIELDS} FROM opportunities o JOIN sources s ON s.id=o.source_id
            JOIN documents d ON d.id=o.document_id
            WHERE {SCOPE} AND o.id=:id
        """, id=notice_id, today=day()).mappings().one_or_none()
    if not item:
        raise HTTPException(404, "Opportunity unavailable")
    return dict(item)


def freshness():
    with app.state.db.connect() as conn:
        return dict(execute(conn, f"""
            SELECT
              (SELECT max(last_success) FROM sources WHERE enabled AND policy_status='approved' AND reviewed_until >= :today)
                AS last_successful_fetch,
              (SELECT count(*) FROM sources WHERE enabled AND policy_status='approved' AND reviewed_until >= :today)
                AS monitored_sources,
              (SELECT count(*) FROM opportunities o JOIN sources s ON s.id=o.source_id
               WHERE {SCOPE} AND ({STATUS})='active') AS active_count
        """, today=day()).mappings().one())


def organizations():
    with app.state.db.connect() as conn:
        return execute(conn, f"""
            SELECT DISTINCT s.organization FROM opportunities o JOIN sources s ON s.id=o.source_id
            WHERE {SCOPE} ORDER BY s.organization
        """, today=day()).scalars().all()


FIELD_LABELS = {"province": "استان", "city": "شهر", "degree": "مقطع", "major": "رشته",
                "duration": "مدت", "reduction": "کسری خدمت", "dispatch": "تاریخ اعزام"}
FACET_FIELDS = ("province", "city", "degree", "major")


def public_fields():
    with app.state.db.connect() as conn:
        rows = execute(conn, f"""
            SELECT z.key,z.value FROM opportunities o JOIN sources s ON s.id=o.source_id,
                jsonb_each_text(o.fields) AS z
            WHERE {SCOPE} AND z.key IN ('province','city','degree','major')
            GROUP BY z.key,z.value ORDER BY z.key,z.value
        """, today=day())
        values = {key: [] for key in FACET_FIELDS}
        for key, value in rows:
            if len(values[key]) < 100:
                values[key].append(value)
        return values


@app.exception_handler(SQLAlchemyError)
async def database_error(_, exc):
    return Response('{"detail":"Database unavailable"}', status_code=503, media_type="application/json")


@app.get("/health/live")
def liveness():
    return {"status": "up"}


@app.get("/health/ready")
def readiness():
    with app.state.db.connect() as conn:
        execute(conn, "SELECT id FROM jobs LIMIT 1")
    return {"status": "ready"}


class Opportunity(BaseModel):
    id: UUID
    url: str
    category: str
    title: str
    deadline: date
    evidence: dict[str, str]
    checked_at: datetime
    organization: str
    sha256: str
    document_id: int
    fields: dict[str, str]
    deadline_precision: str
    status: Literal["active", "expired", "stale"]


class OpportunityPage(BaseModel):
    items: list[Opportunity]
    page: int
    has_next: bool


class Freshness(BaseModel):
    active_count: int
    monitored_sources: int
    last_successful_fetch: datetime | None


@app.get("/api/v1/opportunities", response_model=OpportunityPage)
def opportunities(query: Annotated[Browse, Query()]):
    return browse(query)


@app.get("/api/v1/opportunities/{notice_id}", response_model=Opportunity)
def opportunity(notice_id: UUID):
    return get_opportunity(notice_id)


@app.get("/api/v1/facets")
def facets():
    return {"categories": CATEGORIES, "organizations": organizations(), "statuses": STATE | {"ending": "مهلت نزدیک"},
            **public_fields()}


@app.get("/api/v1/freshness", response_model=Freshness)
def public_freshness():
    return freshness()


def authenticate(request: Request, authorization: str = Header("")):
    token = os.getenv("DIDEBAN_ADMIN_TOKEN", "")
    if len(token) < 32:
        raise HTTPException(503, "Admin access is unconfigured")
    if secrets.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
        return
    if authorization.startswith("Basic "):
        try:
            credentials = b64decode(authorization[6:], validate=True)
        except (Base64Error, ValueError):
            credentials = b""
        if secrets.compare_digest(credentials, ("admin:" + token).encode()):
            if request.method not in {"GET", "HEAD"} and request.headers.get("origin") != (
                f"{request.url.scheme}://{request.url.netloc}"
            ):
                raise HTTPException(403, "Same-origin request required")
            return
    challenge = 'Basic realm="Dideban admin", charset="UTF-8"' if request.url.path == "/admin" else "Bearer"
    raise HTTPException(401, "Authorization required", headers={"WWW-Authenticate": challenge})


@app.get("/api/v1/admin/status", dependencies=[Depends(authenticate)])
def admin_status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    with app.state.db.connect() as conn:
        cycle = execute(conn, "SELECT max(slot) FROM cycles").scalar()
        beats = dict(execute(conn, "SELECT service,last_seen FROM service_heartbeats").all())
        oldest = execute(conn, """
            SELECT min(available_at) FROM jobs WHERE state='queued' AND available_at<=now()
        """).scalar()
        jobs = execute(conn, """
            SELECT id,kind,state,attempts,available_at,last_error,source_id FROM jobs
            ORDER BY id DESC LIMIT 50
        """).mappings()
        sources = execute(conn, """
            SELECT s.id,s.host,s.enabled,s.next_due,s.last_attempt,s.last_success,s.reviewed_until,
                   s.cooldown_until,s.entry_url,s.organization,s.organization_type,s.policy_url,s.policy_notes,
                   s.policy_status,
                   coalesce(s.allowed_path_prefixes,ARRAY[s.path_prefix]) AS allowed_path_prefixes,
                   s.primary_source,s.auto_publish,s.interval_seconds,s.delay_seconds,
                   (SELECT j.last_error FROM jobs j WHERE j.source_id=s.id AND j.last_error IS NOT NULL
                    ORDER BY j.id DESC LIMIT 1) AS last_error
            FROM sources s ORDER BY s.id LIMIT 100
        """).mappings()
        counts = execute(conn, "SELECT state,count(*) FROM jobs GROUP BY state")
        return {"last_cycle": cycle, "worker_heartbeat": beats.get("worker"),
                "beat_heartbeat": beats.get("beat"), "oldest_due_job": oldest,
                "jobs": list(map(dict, jobs)),
                "sources": list(map(dict, sources)), "queue": {state: count for state, count in counts},
                "brave_configured": bool(search_budget()), "tavily_configured": bool(search_budget("tavily"))}


@app.post("/api/v1/admin/sources", dependencies=[Depends(authenticate)])
def register_source(source: Source):
    with app.state.db.begin() as conn:
        return {"id": save_source(conn, source)}


@app.put("/api/v1/admin/sources/{source_id}", dependencies=[Depends(authenticate)])
def update_source(source_id: int, source: Source):
    with app.state.db.begin() as conn:
        result = save_source(conn, source, source_id=source_id)
    if result is None:
        raise HTTPException(404, "Source not found or hostname changed")
    return {"id": result}


class ScopedCrawl(BaseModel):
    url: str | None = None


@app.post("/api/v1/admin/sources/{source_id}/crawl", dependencies=[Depends(authenticate)])
def scoped_crawl(source_id: int, command: ScopedCrawl):
    with app.state.db.begin() as conn:
        execute(conn, "SELECT pg_advisory_xact_lock(5511093)")
        source = execute(conn, """
            SELECT * FROM sources WHERE id=:id AND enabled AND policy_status='approved' AND reviewed_until>=:today
                AND (cooldown_until IS NULL OR cooldown_until<=now()) FOR UPDATE
        """, id=source_id, today=day()).mappings().one_or_none()
        if not source:
            raise HTTPException(409, "Source is disabled, in cooldown, missing or overdue for policy review")
        try:
            target = canonical(command.url or source["entry_url"])
        except FetchError as error:
            raise HTTPException(422, error.code) from None
        if not source_scope(target, source):
            raise HTTPException(422, "URL is outside approved source scope")
        if execute(conn, """
            SELECT 1 FROM jobs WHERE source_id=:id AND state IN ('queued','running') LIMIT 1
        """, id=source_id).scalar():
            raise HTTPException(409, "Work is already queued for this source")
        slot = execute(conn, """
            INSERT INTO cycles(slot) VALUES (date_bin(interval '30 minutes',now(),TIMESTAMPTZ '2000-01-01 UTC'))
            ON CONFLICT(slot) DO UPDATE SET slot=excluded.slot RETURNING slot
        """).scalar_one()
        job_id = execute(conn, """
            INSERT INTO jobs(slot,source_id,target,kind) VALUES (:slot,:source,:target,:kind)
            ON CONFLICT(slot,target,kind) DO NOTHING RETURNING id
        """, slot=slot, source=source_id, target=target,
            kind="index" if target == source["entry_url"] else "notice").scalar()
        if job_id is None:
            raise HTTPException(409, "This target was already scheduled in this slot")
        return {"job_id": job_id}


@app.get("/api/v1/admin/candidates", dependencies=[Depends(authenticate)])
def candidate_queue(response: Response):
    response.headers["Cache-Control"] = "no-store"
    with app.state.db.connect() as conn:
        rows = execute(conn, """
            SELECT url,route,parent,rank,discovered_at,score
            FROM candidates c WHERE NOT EXISTS (
                SELECT 1 FROM sources s WHERE s.host=split_part(c.url,'/',3)
            )
            ORDER BY score DESC, discovered_at DESC, rank LIMIT 50
        """).mappings()
        return {"items": list(map(dict, rows))}


@app.get("/api/v1/admin/duplicate-candidates", dependencies=[Depends(authenticate)])
def duplicate_candidates(response: Response):
    response.headers["Cache-Control"] = "no-store"
    with app.state.db.connect() as conn:
        rows = execute(conn, """
            WITH recent AS (
                SELECT o.*,s.organization FROM opportunities o JOIN sources s ON s.id=o.source_id
                WHERE o.deadline IS NOT NULL AND o.state <> 'retracted'
                ORDER BY o.checked_at DESC,o.id LIMIT 200
            )
            SELECT a.id AS first_id,b.id AS second_id,a.title AS first_title,b.title AS second_title,
                   a.deadline,similarity(a.search_text,b.search_text) AS similarity
            FROM recent a JOIN recent b ON a.id < b.id AND a.deadline=b.deadline
                AND a.category=b.category AND a.organization=b.organization
                AND (a.fields->>'dispatch' IS NULL OR b.fields->>'dispatch' IS NULL
                     OR a.fields->>'dispatch'=b.fields->>'dispatch')
            WHERE similarity(a.search_text,b.search_text)>=0.65
            ORDER BY similarity DESC,a.id,b.id LIMIT 50
        """).mappings()
        return {"items": list(map(dict, rows))}


@app.get("/metrics", dependencies=[Depends(authenticate)], include_in_schema=False)
def metrics():
    with app.state.db.connect() as conn:
        rows = execute(conn, "SELECT state,count(*) FROM jobs GROUP BY state").all()
    lines = ["# TYPE dideban_jobs gauge"]
    lines.extend(f'dideban_jobs{{state="{state}"}} {count}' for state, count in rows)
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4",
                    headers={"Cache-Control": "no-store"})


@app.post("/api/v1/admin/jobs/{job_id}/retry", dependencies=[Depends(authenticate)])
def retry_job(job_id: int):
    with app.state.db.begin() as conn:
        result = execute(conn, """
            UPDATE jobs SET state='queued', available_at=now(), attempts=0, completed_at=NULL
            WHERE id=:id AND state='failed' AND source_id IS NOT NULL RETURNING id
        """, id=job_id).scalar()
    if not result:
        raise HTTPException(409, "Job is unavailable for retry")
    return {"job_id": result}


@app.get("/api/v1/admin/review", dependencies=[Depends(authenticate)])
def review_queue(response: Response):
    response.headers["Cache-Control"] = "no-store"
    with app.state.db.connect() as conn:
        rows = execute(conn, """
            SELECT o.id,o.title,o.url,o.category,o.deadline,o.evidence,o.checked_at,s.organization,o.document_id
            FROM opportunities o JOIN sources s ON s.id=o.source_id
            WHERE o.state='review' ORDER BY o.checked_at DESC,o.id LIMIT 100
        """).mappings()
        return {"items": list(map(dict, rows))}


class Moderation(BaseModel):
    document_id: int = Field(gt=0)
    decision: Literal["approve", "reject", "retract"]
    reason: str = Field(min_length=3, max_length=500)


@app.post("/api/v1/admin/opportunities/{notice_id}/moderate", dependencies=[Depends(authenticate)])
def moderate(notice_id: UUID, review: Moderation):
    reason = review.reason.strip()
    if len(reason) < 3:
        raise HTTPException(422, "A reason is required")
    expected = "published" if review.decision == "retract" else "review"
    state = "published" if review.decision == "approve" else "retracted"
    with app.state.db.begin() as conn:
        changed = execute(conn, """
            UPDATE opportunities o SET state=:state FROM sources s
            WHERE o.id=:id AND o.state=:expected AND o.document_id=:doc AND o.source_id=s.id
              AND (:state <> 'published' OR (
                  o.deadline IS NOT NULL AND o.evidence ? 'deadline'
                  AND s.enabled AND s.policy_status='approved' AND s.primary_source AND s.reviewed_until >= :today
              ))
            RETURNING o.id
        """, id=notice_id, state=state, expected=expected, doc=review.document_id,
            today=day()).scalar()
        if not changed:
            raise HTTPException(409, "Opportunity version is unavailable for that decision")
        execute(conn, """
            INSERT INTO moderation (opportunity_id,document_id,decision,reason)
            VALUES (:id,:doc,:decision,:reason)
        """, id=notice_id, doc=review.document_id, decision=review.decision, reason=reason)
    return {"id": changed, "state": state}


CSS = Path(__file__).with_name("style.css").read_text(encoding="utf-8")


@app.get("/style.css", include_in_schema=False)
def stylesheet():
    return Response(CSS, media_type="text/css")


@app.get("/vazirmatn.woff2", include_in_schema=False)
def font():
    return FileResponse(Path(__file__).with_name("assets") / "vazirmatn-arabic-wght-normal.woff2",
                        media_type="font/woff2", headers={"Cache-Control": "public, max-age=604800"})


def page_html(title, content, status=200):
    return HTMLResponse(f"""<!doctype html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} | دیده‌بان خدمت</title>
<link rel="stylesheet" href="/style.css"></head>
<body><a class="skip" href="#main">رفتن به محتوا</a>
<header><div class="wrap topline">
<a class="brand" href="/">دیده‌بان <span>خدمت</span></a>
<nav aria-label="ناوبری اصلی"><a href="/">فرصت‌ها</a><a href="/?status=expired">آرشیو</a></nav>
</div></header>
<main class="wrap" id="main">{content}</main>
<footer><div class="wrap">دیده‌بان خدمت <span>پیوند به اطلاعیه‌های عمومی ناشران</span></div></footer>
</body></html>""", status_code=status, headers={
        "Content-Security-Policy": "default-src 'none'; style-src 'self'; font-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
    })


@app.get("/admin", dependencies=[Depends(authenticate)], include_in_schema=False)
def admin_page():
    page = page_html("مدیریت", """
<section class="detail">
<h1>مدیریت دیده‌بان</h1>
<p id="admin-message" role="status">در حال دریافت وضعیت</p>
<button type="button" id="reload-admin">به‌روزرسانی</button>
<h2>وضعیت پردازش</h2><ul id="health"></ul>
<h2>منابع</h2><ul id="sources"></ul>
<form id="source-form">
<h3>ثبت یا ویرایش منبع</h3>
<p>نشانی ورودی، محدودهٔ مجاز و شرایط ناشر را بررسی کنید.</p>
<label>نشانی ورودی <input name="entry_url" type="url" required dir="ltr"></label>
<label>مسیرهای مجاز، جداشده با ویرگول <input name="allowed_path_prefixes" value="/" required dir="ltr"></label>
<label>نام ناشر <input name="organization" required maxlength="120"></label>
<label>نوع ناشر <input name="organization_type" value="other" required maxlength="40"></label>
<label>نشانی شرایط ناشر <input name="policy_url" type="url" required dir="ltr"></label>
<label>شواهد مجوز و محدوده <input name="policy_notes" required maxlength="2000"></label>
<label>اعتبار بررسی تا (میلادی) <input name="reviewed_until" type="date" required></label>
<label>نتیجه بررسی شرایط ناشر <select name="policy_status"><option value="pending">در انتظار بررسی</option>
<option value="approved">پایش و نگهداری شواهد مجاز است</option></select></label>
<label>فاصله به ثانیه <input name="interval_seconds" type="number" min="1800" max="86400" value="1800" required></label>
<label>تأخیر درخواست به ثانیه <input name="delay_seconds" type="number" min="2" max="30" value="2" required></label>
<label><input name="enabled" type="checkbox"> فعال</label>
<label><input name="primary_source" type="checkbox"> ناشر اصلی</label>
<label><input name="auto_publish" type="checkbox"> انتشار خودکار</label>
<button type="submit">ذخیره</button>
<button type="reset">منبع جدید</button>
</form>
<h2>سرنخ‌های نیازمند بررسی</h2><ul id="candidates"></ul>
<h2>کارهای اخیر و خطاها</h2><ul id="jobs"></ul>
<h2>صف بررسی انتشار</h2><ul id="review"></ul>
</section>
<script src="/admin.js" defer></script>
""")
    page.headers["Content-Security-Policy"] += "; script-src 'self'; connect-src 'self'"
    page.headers["Cache-Control"] = "no-store"
    page.headers["X-Robots-Tag"] = "noindex"
    return page


@app.get("/admin.js", include_in_schema=False)
def admin_script():
    return FileResponse(Path(__file__).with_name("admin.js"), media_type="application/javascript")


@app.get("/robots.txt", include_in_schema=False)
def public_robots(request: Request):
    base = os.getenv("DIDEBAN_PUBLIC_URL", str(request.base_url)).rstrip("/")
    return Response(f"User-agent: *\nDisallow: /admin\nDisallow: /api/v1/admin\nDisallow: /metrics\nSitemap: {base}/sitemap.xml\n",
                    media_type="text/plain")


@app.get("/sitemap.xml", include_in_schema=False)
def public_sitemap(request: Request):
    base = escape(os.getenv("DIDEBAN_PUBLIC_URL", str(request.base_url)).rstrip("/"))
    with app.state.db.connect() as conn:
        ids = execute(conn, f"""
            SELECT o.id FROM opportunities o JOIN sources s ON s.id=o.source_id
            WHERE {SCOPE} ORDER BY o.checked_at DESC,o.id LIMIT 49999
        """, today=day()).scalars().all()
    locations = [f"{base}/", *(f"{base}/opportunity/{item}" for item in ids)]
    urls = "".join(f"<url><loc>{location}</loc></url>" for location in locations)
    return Response(f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
                    media_type="application/xml")


def jalali(value):
    pretty = jdatetime.date.fromgregorian(date=value).strftime("%Y/%m/%d")
    return pretty.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def card(item):
    return f"""<article class="card">
<div class="card-meta"><span>{CATEGORIES.get(item["category"], "سایر")}</span>
<span>{STATE[item["status"]]}</span></div>
<h3><a href="/opportunity/{item["id"]}">{escape(item["title"])}</a></h3>
<p>{escape(item["organization"])}</p>
<div class="card-meta"><span>مهلت <bdi>{jalali(item["deadline"])}</bdi></span>
<span>بررسی <bdi>{jalali(item["checked_at"].astimezone(TEHRAN).date())}</bdi></span></div></article>"""


def options(values, current):
    return "".join(
        f'<option value="{escape(key)}" {"selected" if key == current else ""}>{escape(label)}</option>'
        for key, label in values.items()
    )


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home(query: Annotated[Browse, Query()]):
    q, category, organization, status, page = query.q, query.category, query.organization, query.status, query.page
    try:
        result = browse(query)
        system = freshness()
        orgs = organizations()
        fields = public_fields()
    except SQLAlchemyError:
        return page_html("دیده‌بان خدمت", '<section class="empty"><h1>اطلاعیه‌ها در دسترس نیستند</h1>'
                         '<p>ارتباط با پایگاه داده قطع است.</p><a href="/">تلاش دوباره</a></section>', 503)
    checked = system["last_successful_fetch"]
    last = jalali(checked.astimezone(TEHRAN).date()) if checked else "هنوز ثبت نشده"
    count = str(system["active_count"]).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    placeholder = "هیچ اطلاعیه‌ای با این فیلترها پیدا نشد." if q or category or organization else (
        "هنوز فرصت تأییدشده‌ای برای این وضعیت ثبت نشده است."
    )
    body = "".join(card(item) for item in result["items"]) or (
        f'<div class="empty"><p>{placeholder}</p><a href="/?status=all">مشاهده همه وضعیت‌ها</a></div>'
    )
    params = {key: value for key, value in query.model_dump().items() if key != "page" and value}
    facet_inputs = "".join(
        f'<label>{FIELD_LABELS[key]}<select name="{key}">'
        f'{options({"": "همه", **{value: value for value in fields[key]}}, getattr(query, key))}'
        '</select></label>'
        for key in FACET_FIELDS if fields[key]
    )
    pager = "".join(
        f'<a href="/?{escape(urlencode(dict(params, page=number)))}">{label}</a>'
        for number, label in ((page - 1, "قبلی"), (page + 1, "بعدی"))
        if 1 <= number <= 500 and (number < page or result["has_next"])
    )
    return page_html("جست‌وجوی فرصت‌ها", f"""
<section class="hero">
<h1>فرصت‌های امریه و<br>جایگزین خدمت</h1>
<p>اطلاعیه‌های دانشگاه‌ها، مراکز پژوهشی و سازمان‌های غیرنظامی را جست‌وجو کنید.</p>
<div class="facts"><span><strong>{count}</strong> فرصت با مهلت باز</span>
<span>آخرین دریافت موفق <bdi>{last}</bdi></span></div>
</section>
<form method="get" class="search" aria-label="جست‌وجو و فیلتر">
<label class="wide">جست‌وجو<input type="search" name="q" maxlength="100" value="{escape(q)}"
 placeholder="عنوان اطلاعیه یا نام سازمان"></label>
<label>نوع فرصت<select name="category">{options({"": "همه دسته‌ها", **CATEGORIES}, category)}</select></label>
<label>سازمان<select name="organization">{options({"": "همه سازمان‌ها", **{o:o for o in orgs}}, organization)}</select></label>
<label>وضعیت<select name="status">{options({**STATE, "ending": "مهلت نزدیک", "all": "همه وضعیت‌ها"}, status)}</select></label>
{facet_inputs}
<label>مهلت از (میلادی)<input name="deadline_from" type="date" value="{escape(query.deadline_from)}"></label>
<label>مهلت تا (میلادی)<input name="deadline_to" type="date" value="{escape(query.deadline_to)}"></label>
<button type="submit">جست‌وجو</button>
</form>
<section class="results"><h2>{"آرشیو اطلاعیه‌ها" if status == "expired" else "اطلاعیه‌ها"}</h2>
<div class="cards">{body}</div>
<nav class="pager" aria-label="صفحه‌های نتایج">{pager}</nav>
</section>""")


@app.get("/opportunity/{notice_id}", response_class=HTMLResponse, include_in_schema=False)
def detail(notice_id: UUID):
    try:
        item = get_opportunity(notice_id)
    except HTTPException:
        return page_html("اطلاعیه در دسترس نیست", '<section class="empty"><h1>اطلاعیه پیدا نشد</h1>'
                         '<a href="/">بازگشت به فرصت‌ها</a></section>', 404)
    source = escape(item["url"])
    evidence = "".join(
        f"<dt>{label}</dt><dd>{escape(item['fields'][key])}"
        f"<blockquote>{escape(item['evidence'].get(key, ''))}</blockquote></dd>"
        for key, label in FIELD_LABELS.items() if key in item["fields"]
    )
    return page_html(item["title"], f"""
<article class="detail">
<a href="/?status={item["status"]}">↩ بازگشت به اطلاعیه‌ها</a>
<p>{escape(item["organization"])} · {CATEGORIES.get(item["category"], "سایر")}</p>
<h1>{escape(item["title"])}</h1>
<dl><dt>وضعیت</dt><dd>{STATE[item["status"]]}</dd>
<dt>مهلت</dt><dd><bdi>{jalali(item["deadline"])}</bdi></dd>
<dt>تاریخ آخرین بررسی</dt><dd><bdi>{jalali(item["checked_at"].astimezone(TEHRAN).date())}</bdi></dd>{evidence}</dl>
<h2>تاریخ درج‌شده در منبع</h2>
<blockquote><bdi>{escape(item["evidence"].get("deadline", ""))}</bdi></blockquote>
<a class="button" href="{source}" rel="nofollow noreferrer">مشاهده اطلاعیه اصلی</a>
</article>""")
