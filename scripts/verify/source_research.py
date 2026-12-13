"""Low-rate, robots-checked metadata probes for explicitly supplied public URLs."""
import argparse
import json
import os
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from app.net import FetchError, canonical, fetch, robots_for, robots_rule
from app.processing import assess, document, feed_entries, notice_hint
from bs4 import BeautifulSoup
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException


def notice_links(url, media, body):
    if media == "text/html":
        tree = BeautifulSoup(body, "html.parser", from_encoding="utf-8")
        pairs = [(a["href"], a.get_text(" ", strip=True) + " " + a.get("title", ""))
                 for a in tree.find_all("a", href=True)]
    elif media in {"application/xml", "text/xml", "application/rss+xml", "application/atom+xml"}:
        pairs = feed_entries(ElementTree.fromstring(body))
    else:
        pairs = []
    hits = {}
    for href, title in pairs:
        if not href or not notice_hint(title, href):
            continue
        try:
            hits[canonical(urljoin(url, href.strip()))] = None
        except FetchError:
            continue
    return list(hits)


def inspect(url, agent):
    url = canonical(url)
    parsed = urlsplit(url)
    result = {"url": url, "checked_at_utc": datetime.now(UTC).isoformat(),
              "robots_http_status": None, "robots_rule": None, "robots_allowed": None,
              "http_status": None, "content_type": None, "sha256": None,
              "notice_link_count": None, "example_notice_url": None, "page_kind": None}
    rules = []

    def robots_trace(target, status, _headers):
        result.update(robots_url=target, robots_http_status=status)

    def get_rules(host, user_agent, delay):
        rules.extend(robots_for(host, user_agent, delay, observe=robots_trace))
        result["robots_rule"] = robots_rule(url, rules)
        result["robots_allowed"] = not bool(result["robots_rule"] and result["robots_rule"][0] == "disallow")
        result["robots_crawl_delay"] = [value for field, value in rules if field == "crawl-delay"]
        return rules

    def page_trace(target, status, headers):
        result.update(final_url=target, http_status=status, content_type=headers.get("content-type"),
                      final_robots_rule=robots_rule(target, rules))

    try:
        final, headers, body = fetch(
            url, {"host": parsed.hostname, "path_prefix": parsed.path or "/", "delay_seconds": 2},
            agent, rules_for=get_rules, observe=page_trace,
        )
        media = headers.get("content-type", "").split(";", 1)[0].strip().lower()
        result.update(sha256=sha256(body).hexdigest(), bytes=len(body))
        title, lines, _, route = document(final, media, body)
        hits = notice_links(final, media, body)
        rating = assess(title, lines, html=media == "text/html", primary=False, auto_publish=False)
        page_kind = ("html_static_content" if lines else "html_without_extracted_content") if route == "link" else route
        result.update(page_kind=page_kind, notice_link_count=len(hits), example_notice_url=next(iter(hits), None),
                      parser_category=rating.category, parser_decision=rating.decision,
                      parser_deadline=rating.deadline.isoformat() if rating.deadline else None)
    except FetchError as error:
        result["error"] = error.code
        if error.code == "robots_denied":
            result["robots_allowed"] = False
    except (ElementTree.ParseError, DefusedXmlException):
        result["error"] = "xml_parse_error"
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("urls", type=Path, help="UTF-8 text file with one explicitly selected URL per line")
    parser.add_argument("--output", type=Path, default=Path("artifacts/source-research.json"))
    parser.add_argument("--contact", default=os.getenv("DIDEBAN_CRAWLER_CONTACT"))
    args = parser.parse_args()
    if not args.contact or not args.contact.isascii() or any(c.isspace() for c in args.contact):
        parser.error("Supply a public maintainer email or HTTPS contact URL")
    urls = list(dict.fromkeys(line.strip() for line in args.urls.read_text(encoding="utf-8-sig").splitlines()
                             if line.strip() and not line.startswith("#")))
    if not urls:
        parser.error("No URLs supplied")
    records = []
    for url in urls:
        report = inspect(url, f"Dideban/0.1 ({args.contact})")
        records.append(report)
        print(json.dumps(report), flush=True)
    args.output.write_text(json.dumps({"records": records}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
