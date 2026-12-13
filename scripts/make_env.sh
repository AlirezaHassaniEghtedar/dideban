#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
python3 - "${1:-}" <<'PY'
import re
import secrets
import sys

contact = sys.argv[1]
if not re.fullmatch(r"(?:mailto:)?[^\s@()]+@[^\s@()]+\.[^\s@()]+|https://[^\s()]+", contact):
    sys.exit("Provide a monitored email or HTTPS contact URL as the first argument.")
try:
    with open(".env", "x", encoding="utf-8") as config:
        config.write(f"POSTGRES_PASSWORD={secrets.token_urlsafe(32)}\n")
        config.write(f"DIDEBAN_ADMIN_TOKEN={secrets.token_urlsafe(32)}\n")
        config.write(f"DIDEBAN_CRAWLER_CONTACT={contact}\nBRAVE_ENABLED=0\n")
except FileExistsError:
    sys.exit(".env already exists.")
print("Created .env. Run docker compose up --build.")
PY
