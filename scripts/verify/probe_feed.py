"""Check a public RSS endpoint without retaining entries or following links."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import sys
from urllib.parse import urlsplit

from app.net import FetchError, canonical, fetch
from app.processing import document


entry = canonical(sys.argv[1])
u = urlsplit(entry)
report = {"entry": entry, "time_utc": datetime.now(timezone.utc).isoformat()}
try:
    final, headers, body = fetch(entry, {"host": u.hostname, "path_prefix": u.path, "delay_seconds": 2},
                                 "Dideban-preflight/0.1")
    media_type = headers.get("content-type", "").split(";", 1)[0].lower().strip()
    report.update(final=final, status=200, media_type=media_type, bytes=len(body),
                  sha256=sha256(body).hexdigest())
    if media_type in ("application/rss+xml", "application/atom+xml", "application/xml", "text/xml"):
        _, _, urls, route = document(final, media_type, body)
        report.update(route=route, candidate_links=len(urls))
    else:
        report["error"] = "unexpected_feed_media_type"
except (FetchError, ValueError) as error:
    report["error"] = getattr(error, "code", type(error).__name__)
print(json.dumps(report))
