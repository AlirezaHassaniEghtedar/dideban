"""Deterministic Persian discovery queries and provider contracts."""
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol
from urllib.parse import urlencode
import json

import jdatetime

from .net import FetchError, canonical, check_status, request


FAMILIES = (
    "فراخوان جذب امریه دانشگاه",
    "فراخوان پذیرش پروژه کسری خدمت",
    "پذیرش پروژه جایگزین خدمت",
    "فراخوان ثبت نام سرباز فناور",
    "امریه شرکت دانش بنیان",
)


def plan(today: date):
    jalali = jdatetime.date.fromgregorian(date=today)
    upcoming = jdatetime.date.fromgregorian(date=today + timedelta(days=42))
    contexts = (
        "",
        f"{jalali.year}",
        f"اعزام {upcoming.year}/{upcoming.month:02d}",
        "کارشناسی ارشد",
        "مهندسی کامپیوتر",
        "تهران",
        "شیراز",
        "تبریز",
        "وزارت علوم",
        "پژوهشگاه",
    )
    return [f"{family} {context}".strip() for context in contexts for family in FAMILIES]


@dataclass(frozen=True)
class Query:
    text: str
    country: str = "ALL"
    language: str | None = None
    freshness: str | None = None
    page: int = 0


class SearchProvider(Protocol):
    def search(self, query: Query) -> list[tuple[int, str]]: ...


@dataclass(frozen=True)
class Brave:
    api_key: str
    agent: str

    def search(self, query: Query) -> list[tuple[int, str]]:
        params = {"q": query.text, "country": query.country, "offset": query.page, "count": 10}
        if query.language:
            params["search_lang"] = query.language
        if query.freshness:
            params["freshness"] = query.freshness
        status, headers, body = request(
            "https://api.search.brave.com/res/v1/web/search?" + urlencode(params), self.agent,
            max_bytes=500_000, headers={"Accept": "application/json",
                                       "X-Subscription-Token": self.api_key},
        )
        check_status(status, headers)
        payload = json.loads(body)
        ranked = []
        for rank, result in enumerate(payload.get("web", {}).get("results", [])[:10], start=1):
            try:
                ranked.append((query.page * 10 + rank, canonical(result["url"])))
            except (FetchError, KeyError, TypeError):
                continue
        return ranked
