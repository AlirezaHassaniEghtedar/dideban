"""Bounded HTTPS for reviewed public sources."""
import http.client
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import ipaddress
import re
import socket
import ssl
import time
from urllib.parse import quote, unquote, unquote_plus, urljoin, urlsplit, urlunsplit


class FetchError(Exception):
    def __init__(self, code, retryable=False, retry_after=0):
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after


def normalized_escapes(value):
    def substitute(match):
        char = chr(int(match.group()[1:], 16))
        return char if re.fullmatch(r"[a-zA-Z0-9._~-]", char) else match.group().upper()

    return re.sub(r"%[0-9a-fA-F]{2}", substitute, value)


def canonical(raw):
    if not raw or len(raw) > 2048 or any(ord(c) <= 32 or ord(c) == 127 for c in raw):
        raise FetchError("invalid_url")
    try:
        u = urlsplit(raw)
        host = (u.hostname or "").encode("idna").decode("ascii").lower()
        port = u.port
    except (ValueError, UnicodeError):
        raise FetchError("invalid_url") from None
    if (u.scheme != "https" or u.username is not None or port not in (None, 443)
            or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]*", host)
            or "\\" in raw):
        raise FetchError("invalid_url")
    decoded = unquote(u.path)
    if re.search(r"%(?:2f|5c|25|00|3f|23|3b)", u.path, re.I) or any(
        part in {".", ".."} for part in decoded.split("/")
    ) or ";" in decoded or any(ord(c) < 32 for c in decoded):
        raise FetchError("ambiguous_path")
    path = normalized_escapes(quote(u.path or "/", safe="/%:@!$&'()*+,=-._~"))
    query = "&".join(
        part for part in u.query.split("&")
        if not unquote_plus(part.partition("=")[0]).lower().startswith("utm_")
        and unquote_plus(part.partition("=")[0]).lower() not in {"fbclid", "gclid"}
    )
    sensitive = {"access_token", "api_key", "auth", "key", "password", "session", "token", "signature"}
    if any(unquote_plus(part.partition("=")[0]).lower() in sensitive for part in query.split("&")):
        raise FetchError("sensitive_query")
    return urlunsplit(("https", host, path, quote(query, safe="/%?:@!$&'()*+,;=-._~"), ""))


def in_scope(url, host, prefix):
    u = urlsplit(url)
    boundary = prefix.rstrip("/")
    return u.hostname == host and (u.path == boundary or u.path.startswith(boundary + "/"))


def addresses(host, port):
    try:
        results = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise FetchError("dns_error", True) from None
    for family, _, _, _, endpoint in results:
        address = ipaddress.ip_address(endpoint[0])
        if not address.is_global or address.is_multicast:
            raise FetchError("nonpublic_address")
    if not results:
        raise FetchError("dns_empty", True)
    return results


class PublicHTTPS(http.client.HTTPSConnection):
    def connect(self):
        family, kind, protocol, _, endpoint = addresses(self.host, self.port)[0]
        with socket.socket(family, kind, protocol) as raw:
            raw.settimeout(self.timeout)
            raw.connect(endpoint)
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def request(url, user_agent, *, max_bytes=2_000_000, headers=None):
    u = urlsplit(canonical(url))
    client = PublicHTTPS(u.hostname, timeout=8, context=ssl.create_default_context())
    limit = time.monotonic() + 20
    try:
        target = u.path + ("?" + u.query if u.query else "")
        client.request("GET", target, headers={
            "User-Agent": user_agent, "Accept-Encoding": "identity", **(headers or {}),
        })
        with client.getresponse() as response:
            meta = dict((key.lower(), value) for key, value in response.getheaders())
            if response.status != 200:
                return response.status, meta, b""
            if meta.get("content-encoding", "identity").lower() != "identity":
                raise FetchError("unsupported_encoding")
            length = meta.get("content-length", "")
            if length.isdecimal() and int(length) > max_bytes:
                raise FetchError("size_limit")
            content = bytearray()
            while block := response.read1(min(65536, max_bytes + 1 - len(content))):
                content.extend(block)
                if len(content) > max_bytes:
                    raise FetchError("size_limit")
                if time.monotonic() > limit:
                    raise FetchError("read_deadline", True)
            return response.status, meta, bytes(content)
    except ssl.SSLError:
        raise FetchError("tls_error", True) from None
    except TimeoutError:
        raise FetchError("timeout", True) from None
    except PermissionError:
        raise FetchError("socket_access", True) from None
    except (OSError, http.client.HTTPException):
        raise FetchError("connection_error", True) from None
    finally:
        client.close()


def check_status(status, headers):
    if status != 200:
        after = headers.get("retry-after", "")
        delay = 0
        if after.isdecimal() and len(after) < 10:
            delay = min(int(after), 86400)
        elif after:
            try:
                remaining = parsedate_to_datetime(after) - datetime.now(timezone.utc)
                delay = max(0, min(86400, int(remaining.total_seconds()) + 1))
            except (ValueError, TypeError, OverflowError):
                pass
        raise FetchError(f"http_{status}", status == 429 or status >= 500, delay)


def robots_permissions(data, agent):
    # Match the most specific applicable group and path rules, including wildcard groups.
    if b"\x00" in data:
        raise FetchError("invalid_robots")
    groups = []
    agents, rules = [], []
    directives = {"allow", "disallow", "crawl-delay"}
    for line in data.decode("utf-8-sig").splitlines():
        field, _, value = line.split("#", 1)[0].partition(":")
        field, value = field.strip().lower(), value.strip()
        if field == "user-agent":
            if rules:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(value.lower())
        elif field in directives and agents:
            rules.append((field, value))
    groups.append((agents, rules))
    product = agent.lower().split("/", 1)[0]
    selected = [r for names, r in groups if product in names]
    if not selected:
        selected = [r for names, r in groups if "*" in names]
    return [rule for group in selected for rule in group]


def allowed_by_robots(url, rules):
    u = urlsplit(url)
    target = normalized_escapes(u.path + ("?" + u.query if u.query else ""))
    matches = []
    for field, pattern in rules:
        if field == "crawl-delay":
            # A single job may issue several requests. Defer this source for policy configuration.
            if pattern.strip("0."):
                raise FetchError("robots_delay_requires_adapter")
            continue
        if pattern.startswith("/"):
            literal = normalized_escapes(quote(pattern.rstrip("$"), safe="/%?:@!$&'()*+,;=-._~"))
            regex = ".*".join(re.escape(part) for part in literal.split("*"))
            if re.match(regex + ("$" if pattern.endswith("$") else ""), target):
                matches.append((len(literal.replace("*", "")), field == "allow"))
    return max(matches, default=(0, True))[1]


def fetch(raw, source, agent):
    url = canonical(raw)
    host = source["host"]
    if not in_scope(url, host, source["path_prefix"]):
        raise FetchError("out_of_scope")
    time.sleep(source["delay_seconds"])
    status, headers, robots = request(f"https://{host}/robots.txt", agent, max_bytes=500_000)
    # Ambiguous policies require review, including redirects and failed policy lookups.
    check_status(status, headers)
    if not headers.get("content-type", "").lower().startswith("text/plain"):
        raise FetchError("invalid_robots_type")
    try:
        rules = robots_permissions(robots, agent)
    except UnicodeDecodeError:
        raise FetchError("invalid_robots") from None
    for _ in range(4):
        if not in_scope(url, host, source["path_prefix"]):
            raise FetchError("out_of_scope")
        if not allowed_by_robots(url, rules):
            raise FetchError("robots_denied")
        time.sleep(source["delay_seconds"])
        status, headers, body = request(url, agent)
        if status in (301, 302, 303, 307, 308) and headers.get("location"):
            url = canonical(urljoin(url, headers["location"]))
            continue
        check_status(status, headers)
        return url, headers, body
    raise FetchError("redirect_limit")
