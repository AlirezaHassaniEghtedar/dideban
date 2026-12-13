"""Conservative, evidence-preserving Persian notice rules."""
from dataclasses import dataclass
from datetime import date
import json
import re
import subprocess
import sys
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from defusedxml import ElementTree
import jdatetime

from .net import canonical, FetchError


TRANSLATION = str.maketrans(
    "يك٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹\u200c",
    "یک01234567890123456789 ",
)
DEADLINE = re.compile(
    r"(?:مهلت(?: ثبت\s*نام)?(?: تا)?|حداکثر تا)\s*[:：]?\s*"
    r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?![\d/])"
)
TAXONOMY = {
    "amriyeh": ("امریه", "امریه دانشگاهی"),
    "research-reduction": ("کسری خدمت", "پروژه کسری"),
    "research-replacement": ("جایگزین خدمت",),
    "technology": ("سرباز فناور",),
    "knowledge-based": ("دانش بنیان",),
}


def normalize(value):
    value = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", value.translate(TRANSLATION))
    return " ".join(value.split())


def clean(value):
    # Keep right-to-left text while stripping explicit direction overrides.
    return " ".join(re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", " ", value).split())


def links(base, raw_urls, limit=100):
    candidates = {}
    for raw in raw_urls:
        try:
            candidates[canonical(urljoin(base, raw.strip()))] = None
        except FetchError:
            continue
        if len(candidates) == limit:
            break
    return list(candidates)


def document(url, content_type, body):
    if content_type in {"application/xml", "text/xml", "application/rss+xml", "application/atom+xml"}:
        root = ElementTree.fromstring(body)
        tag = root.tag.rsplit("}", 1)[-1]
        if tag not in {"rss", "feed", "urlset", "sitemapindex", "RDF"}:
            raise FetchError("unknown_xml_document")
        raw = (
            element.get("href") or element.text or ""
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] in {"link", "loc"}
            and element.get("rel", "alternate") == "alternate"
        )
        route = "sitemap-index" if tag == "sitemapindex" else "sitemap" if tag == "urlset" else "feed"
        return "", [], links(url, raw), route
    if content_type == "text/html":
        html = BeautifulSoup(body, "html.parser")
        for element in html(["script", "style", "iframe", "noscript", "form"]):
            element.decompose()
        urls = links(url, (a["href"] for a in html.find_all("a", href=True)))
        heading = html.find("h1") or html.title
        content = html.find("article") or html.find("main") or html.body or html
        if not heading or content is html or content is html.body:
            return "", [], urls, "link"
        lines = [clean(line) for line in content.stripped_strings]
        return clean(heading.get_text(" ", strip=True))[:250], lines, urls, "link"
    if content_type == "application/pdf":
        try:
            result = subprocess.run([sys.executable, "-m", "app.pdf_text"], input=body,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    timeout=12, check=True)
        except subprocess.TimeoutExpired:
            raise FetchError("pdf_timeout") from None
        except subprocess.CalledProcessError:
            raise FetchError("pdf_parse_failed") from None
        pages = json.loads(result.stdout)
        lines = [clean(line) for page in pages for line in page.splitlines()]
        return next((line for line in lines if line), "")[:250], lines, [], "pdf"
    raise FetchError("unsupported_type")


@dataclass
class Assessment:
    category: str | None
    deadline: date | None
    evidence: dict
    decision: str


def assess(title, lines, *, html, primary, auto_publish):
    ntitle = normalize(title)
    categories = [
        key for key, terms in TAXONOMY.items() if any(term in ntitle for term in terms)
    ]
    if not categories:
        return Assessment(None, None, {}, "irrelevant")
    category = categories[0]
    evidence = {"title": title}
    dates = {}
    conflicts = False
    for line in lines:
        normalized = normalize(line)
        matches = list(DEADLINE.finditer(normalized))
        if re.search(r"تمدید|لغو|تکمیل ظرفیت|پایان ثبت", normalized) or (
            "مهلت" in normalized and not matches
        ):
            conflicts = True
        for match in matches:
            year, month, day = map(int, match.groups())
            try:
                if not 1390 <= year <= 1499:
                    raise ValueError
                deadline = jdatetime.date(year, month, day).togregorian()
            except ValueError:
                conflicts = True
                continue
            # Keep an exact, short substring. Longer or differently formatted lines need review.
            raw_match = re.search(r"[\d]{4}[/-][\d]{1,2}[/-][\d]{1,2}", line)
            if len(matches) != 1 or not raw_match:
                conflicts = True
                continue
            raw_date = raw_match.group()
            if tuple(map(int, re.split(r"[/-]", normalize(raw_date)))) != (year, month, day):
                conflicts = True
                continue
            dates[deadline] = raw_date
    deadline = None
    if len(dates) == 1:
        deadline, quote = next(iter(dates.items()))
        evidence["deadline"] = quote
    actionable = any(token in ntitle for token in ("فراخوان", "جذب", "ثبت نام", "پذیرش"))
    educational = any(token in ntitle for token in ("راهنما", "چیست", "نحوه", "آموزش"))
    eligible = (
        html and primary and auto_publish and actionable and not educational
        and len(categories) == 1 and deadline and not conflicts
    )
    return Assessment(category, deadline, evidence, "published" if eligible else "review")
