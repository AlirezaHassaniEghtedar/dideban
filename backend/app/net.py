"""Bounded HTTPS for reviewed public sources."""
import http.client
import ipaddress
import re
import socket
import ssl
import time
import zlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, unquote, unquote_plus, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup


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
        endpoints = addresses(self.host, self.port)
        attempt_timeout = min(3, self.timeout / len(endpoints))
        failure = None
        for family, kind, protocol, _, endpoint in endpoints:
            try:
                with socket.socket(family, kind, protocol) as raw:
                    raw.settimeout(attempt_timeout)
                    raw.connect(endpoint)
                    self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
                    self.sock.settimeout(self.timeout)
                return
            except OSError as error:
                failure = error
        raise failure or TimeoutError()


def request(url, user_agent, *, max_bytes=2_000_000, headers=None, method="GET", payload=None):
    u = urlsplit(canonical(url))
    client = PublicHTTPS(u.hostname, timeout=8, context=ssl.create_default_context())
    limit = time.monotonic() + 20
    try:
        target = u.path + ("?" + u.query if u.query else "")
        client.request(method, target, body=payload, headers={
            "User-Agent": user_agent, "Accept-Encoding": "gzip, identity", **(headers or {}),
        })
        with client.getresponse() as response:
            meta = dict((key.lower(), value) for key, value in response.getheaders())
            if response.status != 200:
                return response.status, meta, b""
            encoding = meta.get("content-encoding", "identity").strip().lower()
            if encoding not in {"identity", "gzip"}:
                raise FetchError("unsupported_encoding")
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding == "gzip" else None
            length = meta.get("content-length", "")
            wire_limit = max_bytes + (65536 if decoder else 0)
            if length.isdecimal() and int(length) > wire_limit:
                raise FetchError("size_limit")
            content = bytearray()
            received = 0
            while block := response.read1(min(65536, wire_limit + 1 - received)):
                received += len(block)
                decoded = decoder.decompress(block, max_bytes + 1 - len(content)) if decoder else block
                content.extend(decoded)
                if len(content) > max_bytes or received > wire_limit:
                    raise FetchError("size_limit")
                if time.monotonic() > limit:
                    raise FetchError("read_deadline", True)
                if decoder and decoder.unused_data:
                    raise FetchError("invalid_gzip")
            if decoder and not decoder.eof:
                raise FetchError("invalid_gzip")
            return response.status, meta, bytes(content)
    except zlib.error:
        raise FetchError("invalid_gzip") from None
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
    groups = []
    agents, rules = [], []
    directives = {"allow", "disallow", "crawl-delay"}
    for line in data.decode("utf-8-sig", errors="replace").splitlines():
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


def robots_rule(url, rules):
    u = urlsplit(url)
    target = normalized_escapes(u.path + ("?" + u.query if u.query else ""))
    matches = []
    for field, pattern in rules:
        if field in {"allow", "disallow"} and pattern.startswith("/"):
            literal = normalized_escapes(quote(pattern.rstrip("$"), safe="/%?:@!$&'()*+,;=-._~"))
            regex = ".*".join(re.escape(part) for part in literal.split("*"))
            if re.match(regex + ("$" if pattern.endswith("$") else ""), target):
                matches.append((len(literal.replace("*", "")), field == "allow", field, pattern))
    return max(matches)[2:] if matches else None


def allowed_by_robots(url, rules):
    if any(field == "crawl-delay" and value.strip("0.") for field, value in rules):
        raise FetchError("robots_delay_requires_adapter")
    rule = robots_rule(url, rules)
    return rule is None or rule[0] == "allow"


REDIRECTS = {301, 302, 303, 307, 308}


def robots_for(host, agent, delay, *, observe=None):
    url = f"https://{host}/robots.txt"
    base = host.removeprefix("www.")
    for hop in range(6):
        time.sleep(delay)
        try:
            status, headers, body = request(url, agent, max_bytes=512_000)
            if observe:
                observe(url, status, headers)
            if status in {404, 410}:
                return []
            if status in REDIRECTS and headers.get("location"):
                url = canonical(urljoin(url, headers["location"]))
                if urlsplit(url).hostname not in {base, f"www.{base}"}:
                    raise FetchError("redirect_scope")
                if hop == 5:
                    raise FetchError("redirect_limit")
                continue
            check_status(status, headers)
        except FetchError as error:
            raise FetchError("robots_" + error.code, error.retryable, error.retry_after) from None
        media = headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media == "text/html" or body.lstrip().startswith(b"<"):
            plain = body.lstrip()
            if plain.startswith(b"<"):
                soup = BeautifulSoup(plain, "html.parser")
                for tag in soup(["script", "style", "head"]):
                    tag.decompose()
                candidates = [tag.get_text() for tag in soup.find_all("pre")] or [soup.get_text("\n")]
                body = "\n".join(candidates).encode("utf-8")
            if not re.search(rb"(?im)^\s*user-agent\s*:", body):
                raise FetchError("robots_unrecognized_html", True)
        elif media != "text/plain":
            raise FetchError("robots_invalid_type", True)
        return robots_permissions(body, agent)
    raise AssertionError("unreachable")


def source_scope(url, source):
    prefixes = source.get("allowed_path_prefixes") or [source["path_prefix"]]
    return any(in_scope(url, source["host"], prefix) for prefix in prefixes)


def fetch(raw, source, agent, *, rules_for=robots_for, observe=None):
    url = canonical(raw)
    host = source["host"]
    if not source_scope(url, source):
        raise FetchError("out_of_scope")
    rules = rules_for(host, agent, source["delay_seconds"])
    for _ in range(6):
        if not source_scope(url, source):
            raise FetchError("out_of_scope")
        if not allowed_by_robots(url, rules):
            raise FetchError("robots_denied")
        time.sleep(source["delay_seconds"])
        status, headers, body = request(url, agent)
        if observe:
            observe(url, status, headers)
        if status in REDIRECTS and headers.get("location"):
            url = canonical(urljoin(url, headers["location"]))
            continue
        check_status(status, headers)
        return url, headers, body
    raise FetchError("redirect_limit")
