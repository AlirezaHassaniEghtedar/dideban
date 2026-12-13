"""Validate local Compose inputs without logging credential values."""
import os
import re


def validate_environment():
    password = os.getenv("POSTGRES_PASSWORD", "")
    token = os.getenv("DIDEBAN_ADMIN_TOKEN", "")
    contact = os.getenv("DIDEBAN_CRAWLER_CONTACT", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{24,}", password):
        raise SystemExit("POSTGRES_PASSWORD: set at least 24 URL-safe characters in .env")
    if len(token) < 32 or not token.isascii() or any(c.isspace() for c in token):
        raise SystemExit("DIDEBAN_ADMIN_TOKEN: set at least 32 ASCII characters without whitespace in .env")
    if not re.fullmatch(r"(?:mailto:)?[^\s@()]+@[^\s@()]+\.[^\s@()]+|https://[^\s()]+", contact):
        raise SystemExit("DIDEBAN_CRAWLER_CONTACT: set a monitored email or HTTPS contact URL in .env")
