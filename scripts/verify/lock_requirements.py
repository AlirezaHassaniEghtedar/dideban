"""Convert a PyPI pip --report resolution into a platform-specific hash lock."""
import argparse
import json
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("report", type=Path)
parser.add_argument("lock", type=Path)
parser.add_argument("--architecture", default="x86-64", choices=("x86-64", "ARM64"))
args = parser.parse_args()
report = json.loads(args.report.read_text(encoding="utf-8"))
requirements = []
for entry in report["install"]:
    name = re.sub(r"[-_.]+", "-", entry["metadata"]["name"]).lower()
    version = entry["metadata"]["version"]
    digest = entry["download_info"]["archive_info"]["hashes"]["sha256"]
    requirements.append(f"{name}=={version} --hash=sha256:{digest}")
args.lock.write_text(
    f"# Generated from pip --report. Python 3.13, {args.architecture}.\n"
    + "\n".join(sorted(requirements)) + "\n",
    encoding="utf-8",
)
