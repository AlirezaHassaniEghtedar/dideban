from contextlib import asynccontextmanager
from datetime import date, datetime
from html import escape
import os
from pathlib import Path
import secrets
from urllib.parse import urlencode
from uuid import UUID
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.responses import FileResponse, HTMLResponse
import jdatetime
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from .pipeline import TEHRAN, engine, execute, search_budget
from .processing import normalize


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
    o.state='published' AND s.enabled AND s.reviewed_until >= :today
"""
STATUS = """
    CASE WHEN o.deadline < :today THEN 'expired'
        WHEN o.recheck_needed OR o.checked_at < now()-interval '7 days' THEN 'stale'
        ELSE 'active' END
"""
FIELDS = f"""
    o.id,o.url,o.category,o.title,o.deadline,o.evidence,o.checked_at,
    s.organization,d.sha256, d.id AS document_id, {STATUS} AS status
"""


def browse(q, category, organization, status, page):
    filters = {
        "today": day(), "q": normalize(q), "category": category,
        "organization": organization, "status": status, "offset": (page - 1) * 12,
    }
    with app.state.db.connect() as conn:
        rows = execute(conn, f"""
            SELECT {FIELDS} FROM opportunities o JOIN sources s ON s.id=o.source_id
            JOIN documents d ON d.id=o.document_id
            WHERE {SCOPE}
              AND (:q='' OR strpos(o.search_text,:q)>0)
              AND (:category='' OR o.category=:category)
              AND (:organization='' OR s.organization=:organization)
              AND (:status='all' OR ({STATUS})=:status)
            ORDER BY o.checked_at DESC,o.id LIMIT 13 OFFSET :offset
        """, **filters).mappings().all()
    return {"items": [dict(row) for row in rows[:12]], "page": page, "has_next": len(rows) > 12}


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
              (SELECT max(last_success) FROM sources WHERE enabled AND reviewed_until >= :today)
                AS last_successful_fetch,
              (SELECT count(*) FROM sources WHERE enabled AND reviewed_until >= :today)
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
def opportunities(
    q: str = Query("", max_length=100),
    category: str = Query("", max_length=50),
    organization: str = Query("", max_length=120),
    status: str = Query("active", pattern="^(active|expired|stale|all)$"),
    page: int = Query(1, ge=1, le=500),
):
    return browse(q, category, organization, status, page)


@app.get("/api/v1/opportunities/{notice_id}", response_model=Opportunity)
def opportunity(notice_id: UUID):
    return get_opportunity(notice_id)


@app.get("/api/v1/facets")
def facets():
    return {"categories": CATEGORIES, "organizations": organizations(), "statuses": STATE}


@app.get("/api/v1/freshness", response_model=Freshness)
def public_freshness():
    return freshness()


def authenticate(authorization: str = Header("")):
    token = os.getenv("DIDEBAN_ADMIN_TOKEN", "")
    if len(token) < 32:
        raise HTTPException(503, "Admin access is unconfigured")
    expected = ("Bearer " + token).encode()
    if not secrets.compare_digest(authorization.encode(), expected):
        raise HTTPException(401, "Authorization required", headers={"WWW-Authenticate": "Bearer"})


@app.get("/api/v1/admin/status", dependencies=[Depends(authenticate)])
def admin_status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    with app.state.db.connect() as conn:
        cycle = execute(conn, "SELECT max(slot) FROM cycles").scalar()
        heartbeat = execute(conn, "SELECT max(last_seen) FROM workers").scalar()
        jobs = execute(conn, """
            SELECT id,kind,state,attempts,available_at,last_error,source_id FROM jobs
            ORDER BY id DESC LIMIT 50
        """).mappings()
        sources = execute(conn, """
            SELECT id,host,enabled,next_due,last_attempt,last_success,reviewed_until,cooldown_until
            FROM sources ORDER BY id LIMIT 100
        """).mappings()
        counts = execute(conn, "SELECT state,count(*) FROM jobs GROUP BY state")
        return {"last_cycle": cycle, "worker_heartbeat": heartbeat, "jobs": list(map(dict, jobs)),
                "sources": list(map(dict, sources)), "queue": {state: count for state, count in counts},
                "brave_configured": bool(search_budget())}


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
                  AND s.enabled AND s.primary_source AND s.reviewed_until >= :today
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
def home(
    q: str = Query("", max_length=100),
    category: str = Query("", max_length=50),
    organization: str = Query("", max_length=120),
    status: str = Query("active", pattern="^(active|expired|stale|all)$"),
    page: int = Query(1, ge=1, le=500),
):
    try:
        result = browse(q, category, organization, status, page)
        system = freshness()
        orgs = organizations()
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
    params = dict(q=q, category=category, organization=organization, status=status)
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
<label>وضعیت<select name="status">{options({**STATE, "all": "همه وضعیت‌ها"}, status)}</select></label>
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
    return page_html(item["title"], f"""
<article class="detail">
<a href="/?status={item["status"]}">↩ بازگشت به اطلاعیه‌ها</a>
<p>{escape(item["organization"])} · {CATEGORIES.get(item["category"], "سایر")}</p>
<h1>{escape(item["title"])}</h1>
<dl><dt>وضعیت</dt><dd>{STATE[item["status"]]}</dd>
<dt>مهلت</dt><dd><bdi>{jalali(item["deadline"])}</bdi></dd>
<dt>تاریخ آخرین بررسی</dt><dd><bdi>{jalali(item["checked_at"].astimezone(TEHRAN).date())}</bdi></dd></dl>
<h2>تاریخ درج‌شده در منبع</h2>
<blockquote><bdi>{escape(item["evidence"].get("deadline", ""))}</bdi></blockquote>
<a class="button" href="{source}" rel="nofollow noreferrer">مشاهده اطلاعیه اصلی</a>
</article>""")
