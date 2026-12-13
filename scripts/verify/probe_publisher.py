"""Inspect an official homepage for feed and rights references without storing page content."""
import json
import sys
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from app.net import FetchError, canonical, fetch
from app.processing import links


entry = canonical(sys.argv[1])
u = urlsplit(entry)
try:
    final, headers, body = fetch(entry, {"host": u.hostname, "path_prefix": "/", "delay_seconds": 2},
                                 "Dideban-preflight/0.1")
    soup = BeautifulSoup(body, "html.parser")
    feed_links = [link["href"] for link in soup.find_all("link", href=True)
                  if "rss" in link.get("type", "").lower() or "atom" in link.get("type", "").lower()]
    references = [a["href"] for a in soup.find_all("a", href=True)
                  if any(token in a["href"].lower() for token in ("rss", "copyright", "terms", "privacy"))]
    print(json.dumps({"entry": entry, "final": final, "http_status": 200,
                      "media_type": headers.get("content-type"), "bytes": len(body),
                      "references": links(final, feed_links + references, 25)}, ensure_ascii=True))
except FetchError as error:
    print(json.dumps({"entry": entry, "error": error.code}))
