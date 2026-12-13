"""Deterministic Persian discovery queries and provider contracts."""
import json
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol
from urllib.parse import urlencode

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


def ranked_urls(results, start=0):
    ranked = []
    for rank, result in enumerate(results[:10], start=start + 1):
        try:
            ranked.append((rank, canonical(result["url"])))
        except (FetchError, KeyError, TypeError):
            continue
    return ranked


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
        return ranked_urls(payload.get("web", {}).get("results", []), start=query.page * 10)


@dataclass(frozen=True)
class Tavily:
    api_key: str
    agent: str

    def search(self, query: Query) -> list[tuple[int, str]]:
        if query.page or query.freshness or query.country != "ALL":
            raise ValueError("This Tavily adapter supports one global results page")
        parameters = {"query": query.text, "search_depth": "basic", "max_results": 10,
                      "auto_parameters": False, "include_raw_content": False, "include_answer": False}
        if query.language:
            parameters["language"] = query.language
        status, headers, body = request(
            "https://api.tavily.com/search", self.agent, method="POST",
            payload=json.dumps(parameters).encode("utf-8"), max_bytes=500_000,
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.api_key},
        )
        check_status(status, headers)
        return ranked_urls(json.loads(body).get("results", []))
