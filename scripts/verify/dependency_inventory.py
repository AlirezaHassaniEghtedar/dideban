"""Create an inventory of pinned dependencies and their declared license metadata."""
import json
import sys
from pathlib import Path


def record(entry, platform):
    data = entry["metadata"]
    expression = data.get("license_expression")
    declared = (data.get("license") or "").strip()
    classifiers = [item for item in data.get("classifier", []) if item.startswith("License ::")]
    return {
        "package": data["name"],
        "version": data["version"],
        "platform": platform,
        "license_expression": expression,
        "license_classifiers": classifiers,
        "short_license_field": declared if 0 < len(declared) < 100 else None,
    }


entries = []
for platform, name in zip(("linux-x64", "windows-x64"), sys.argv[1:], strict=True):
    report = json.loads(Path(name).read_text(encoding="utf-8"))
    entries.extend(record(item, platform) for item in report["install"])
print(json.dumps({
    "python": sorted(entries, key=lambda item: (item["package"].lower(), item["platform"])),
    "font": {"name": "Vazirmatn", "distribution": "@fontsource-variable/vazirmatn@5.3.1",
             "license": "OFL-1.1", "package_sha256": "398fb9ba96fc62f2f547981da241cace8f1849a02d81a2c6c7db2cb9d525b013"},
}, indent=2))
