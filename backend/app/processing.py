"""Conservative, evidence-preserving Persian notice rules."""
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urljoin

import jdatetime
from bs4 import BeautifulSoup
from defusedxml import ElementTree

from .net import FetchError, canonical

TRANSLATION = str.maketrans(
    "يك٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹\u200c",
    "یک01234567890123456789 ",
)
MONTHS = "فروردین اردیبهشت خرداد تیر مرداد شهریور مهر آبان آذر دی بهمن اسفند".split()
MONTH = "|".join(MONTHS)
DEADLINE = re.compile(
    r"(?:مهلت(?:\s+(?:ثبت\s*نام|ارسال(?:\s+مدارک)?|نام\s*نویسی))?"
    r"|حداکثر\s+تا|تا\s+تاریخ|تا\s+پایان)\s*[:：،؛]?\s*"
    r"(?:تا\s+)?(?:پایان\s+)?(?:روز\s+|تاریخ\s+)?"
)
DATE_VALUE = re.compile(
    rf"(?:(?P<year>1[34]\d{{2}})[/-](?P<month>\d{{1,2}})(?:[/-](?P<day>\d{{1,2}}))?"
    rf"|(?:(?P<day_name>\d{{1,2}})\s+)?(?P<month_name>{MONTH})"
    rf"(?:\s*ماه)?(?:\s+(?:سال\s+)?(?P<year_name>1[34]\d{{2}}))?"
    rf"|(?P<year_only>1[34]\d{{2}}))(?![\w/-])"
)
TAXONOMY = {
    "amriyeh": ("امریه", "جذب سرباز"),
    "research-reduction": ("کسری خدمت", "پروژه کسری"),
    "research-replacement": ("جایگزین خدمت", "پژوهشگر سرباز", "نخبه سرباز", "سرباز پژوهشگر"),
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
        html = BeautifulSoup(body, "html.parser", from_encoding="utf-8")
        for element in html(["script", "style", "iframe", "noscript", "form"]):
            element.decompose()
        urls = links(url, (a["href"] for a in html.find_all("a", href=True)))
        for element in html(["nav", "aside", "footer"]):
            element.decompose()
        content = None
        for selector in ("article", "main", "[role=main]",
                         ".entry-content, .item-page, .post, .entry, #content, .content"):
            blocks = html.select(selector)
            if blocks:
                content = max(blocks, key=lambda node: len(node.get_text(strip=True)))
                break
        if content is None:
            content = max(html.find_all(["div", "section"]),
                          key=lambda node: len(node.get_text(strip=True)), default=html.body or html)
        metadata = html.find("meta", property="og:title")
        heading = content.find("h1") or html.find("h1")
        title = metadata.get("content", "") if metadata else ""
        if not title and heading:
            title = heading.get_text(" ", strip=True)
        if not title and html.title:
            title = re.split(r"\s+[|–—-]\s+", html.title.get_text(" ", strip=True), maxsplit=1)[0]
        blocks = content.find_all(["p", "li", "h1", "h2", "h3", "h4", "td"])
        lines = [clean(line) for line in content.stripped_strings] if not blocks else [
            clean(node.get_text(" ", strip=True)) for node in blocks
        ]
        return clean(title)[:250], lines, urls, "link"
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
    deadline_precision: str = "unknown"
    fields: dict[str, str] = field(default_factory=dict)


LABELS = {
    "province": ("استان",), "city": ("شهر", "شهرستان"),
    "degree": ("مقطع تحصیلی", "مدرک تحصیلی"), "major": ("رشته تحصیلی", "رشته های تحصیلی"),
    "duration": ("مدت پروژه", "مدت خدمت"), "reduction": ("میزان کسری خدمت", "مدت کسری خدمت"),
    "dispatch": ("تاریخ اعزام",),
}


def explicit_fields(lines, evidence):
    candidates = {key: {} for key in LABELS}
    for line in lines:
        label, separator, value = line.partition(":")
        if not separator:
            label, separator, value = line.partition("：")
        value = value.strip()
        if not separator or not 1 <= len(value) <= 120 or re.search(r"@|https?://|\d{8,}", value):
            continue
        for key, aliases in LABELS.items():
            if normalize(label) in aliases:
                candidates[key][normalize(value)] = (value, line)
    fields = {}
    for key, matches in candidates.items():
        if len(matches) == 1:
            fields[key], evidence[key] = next(iter(matches.values()))
    return fields


def deadline_values(line):
    folded = line.translate(TRANSLATION)
    for cue in DEADLINE.finditer(folded):
        match = DATE_VALUE.match(folded, cue.end())
        if match is None:
            continue
        year = match["year"] or match["year_name"] or match["year_only"]
        month = match["month"] or (MONTHS.index(match["month_name"]) + 1 if match["month_name"] else None)
        day = match["day"] or match["day_name"]
        value = None
        precision = "unknown" if not year else "year"
        if year and month:
            precision = "month" if 1 <= int(month) <= 12 else "ambiguous"
        if year and month and day:
            try:
                value = jdatetime.date(int(year), int(month), int(day)).togregorian()
                precision = "day"
            except ValueError:
                precision = "ambiguous"
        yield value, precision, line[match.start():match.end()], match.group()


def assess(title, lines, *, html, primary, auto_publish):
    ntitle = normalize(title)
    lead = normalize(" ".join([title, *lines[:8]]))
    categories = [
        key for key, terms in TAXONOMY.items() if any(term in lead for term in terms)
    ]
    if "amriyeh" in categories and len(categories) > 1 and "امریه" not in lead:
        categories.remove("amriyeh")
    if not categories:
        return Assessment(None, None, {}, "irrelevant")
    category = categories[0]
    evidence = {"title": title}
    dates = {}
    conflicts = False
    for line in lines:
        normalized = normalize(line)
        if re.search(r"تمدید|لغو|تکمیل ظرفیت|پایان ثبت|مهلت.+به پایان رسید", normalized):
            conflicts = True
        for value, precision, quote, folded in deadline_values(line):
            dates[(precision, value if value else folded)] = (value, precision, quote)
    deadline = None
    precision = "ambiguous" if dates else "unknown"
    if len(dates) == 1:
        deadline, precision, quote = next(iter(dates.values()))
        evidence["deadline"] = quote
    actionable = any(token in lead for token in ("فراخوان", "جذب", "ثبت نام", "پذیرش"))
    educational = any(token in ntitle for token in ("راهنما", "چیست", "نحوه", "آموزشی", "نتایج", "قدیمی"))
    eligible = (
        html and primary and auto_publish and actionable and not educational
        and len(categories) == 1 and deadline and not conflicts
    )
    fields = explicit_fields(lines, evidence)
    return Assessment(category, deadline, evidence, "published" if eligible else "review", precision, fields)
