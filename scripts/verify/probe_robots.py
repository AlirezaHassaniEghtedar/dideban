"""One read-only policy probe per supplied HTTPS robots.txt endpoint."""
from datetime import datetime, timezone
import json
import sys
from urllib.parse import urlsplit

from app.net import FetchError, canonical, request


for raw in sys.argv[1:]:
    url = canonical(raw)
    path = urlsplit(url)
    if path.path != "/robots.txt" or path.query:
        raise SystemExit("Only robots.txt endpoints are allowed")
    evidence = {"url": url, "time_utc": datetime.now(timezone.utc).isoformat()}
    try:
        status, headers, body = request(url, "Dideban-preflight/0.1", max_bytes=500_000)
        evidence.update(http_status=status, content_type=headers.get("content-type"), bytes=len(body))
    except FetchError as exc:
        evidence["error"] = exc.code
    print(json.dumps(evidence), flush=True)
