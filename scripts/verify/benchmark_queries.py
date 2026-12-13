"""Freeze the current planner as a set for later human labelling."""
from datetime import date
import json
import sys

from app.discovery import plan


today = date.fromisoformat(sys.argv[1])
print(json.dumps({
    "as_of_tehran": today.isoformat(),
    "queries": [{"query": item, "labels": None} for item in plan(today)],
    "known_notices": [],
    "provider": None,
    "status": "UNLABELLED",
}, indent=2))
