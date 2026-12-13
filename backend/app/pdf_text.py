"""Run bounded PDF text extraction in a disposable child process."""
from io import BytesIO
import json
import sys

from pypdf import PdfReader


def extract(body):
    reader = PdfReader(BytesIO(body))
    if reader.is_encrypted or len(reader.pages) > 20:
        raise ValueError("PDF cannot be inspected within limits")
    pages = []
    size = 0
    for page in reader.pages:
        text = page.extract_text() or ""
        size += len(text)
        if size > 100_000:
            raise ValueError("PDF text limit exceeded")
        pages.append(text)
    return pages


if __name__ == "__main__":
    if sys.platform.startswith("linux"):
        import resource

        limit = 192 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    data = sys.stdin.buffer.read(2_000_001)
    if len(data) > 2_000_000:
        raise SystemExit(1)
    try:
        print(json.dumps(extract(data)))
    except Exception:
        raise SystemExit(1) from None
