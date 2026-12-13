"""Shared validation and persistence for reviewed source registrations."""
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import text

from .net import FetchError, canonical, in_scope


class Source(BaseModel):
    entry_url: str
    allowed_path_prefixes: list[str] = Field(default_factory=lambda: ["/"], min_length=1, max_length=20)
    organization: str = Field(min_length=2, max_length=120)
    organization_type: str = Field(default="other", min_length=2, max_length=40)
    policy_url: str
    policy_notes: str = Field(min_length=3, max_length=2000)
    reviewed_until: date
    enabled: bool = False
    policy_status: Literal["pending", "approved"] = "pending"
    primary_source: bool = False
    auto_publish: bool = False
    interval_seconds: int = Field(default=1800, ge=1800, le=86400)
    delay_seconds: int = Field(default=2, ge=2, le=30)

    @field_validator("entry_url", "policy_url")
    @classmethod
    def https_url(cls, value):
        try:
            return canonical(value)
        except FetchError as error:
            raise ValueError(error.code) from None

    @property
    def host(self):
        return urlsplit(self.entry_url).hostname

    @model_validator(mode="after")
    def verify_scope(self):
        for prefix in self.allowed_path_prefixes:
            if not prefix.startswith("/") or "?" in prefix or "#" in prefix:
                raise ValueError("Each allowed prefix must be an absolute URL path")
        try:
            self.allowed_path_prefixes = list(dict.fromkeys(
                urlsplit(canonical(f"https://{self.host}{prefix}")).path
                for prefix in self.allowed_path_prefixes
            ))
        except FetchError as error:
            raise ValueError(error.code) from None
        if not any(in_scope(self.entry_url, self.host, prefix) for prefix in self.allowed_path_prefixes):
            raise ValueError("The entry URL must be within an allowed path")
        if self.auto_publish and not self.primary_source:
            raise ValueError("Automatic publication requires a primary source")
        if self.enabled and self.policy_status != "approved":
            raise ValueError("Confirm the publisher policy before enabling this source")
        return self


def save_source(conn, source, *, bootstrap=False, source_id=None):
    values = source.model_dump() | {"host": source.host, "id": source_id}
    changes = """
        entry_url=:entry_url,path_prefix=(CAST(:allowed_path_prefixes AS text[]))[1],
        allowed_path_prefixes=:allowed_path_prefixes,organization=:organization,
        organization_type=:organization_type,policy_url=:policy_url,policy_notes=:policy_notes,
        policy_status=:policy_status,
        reviewed_until=:reviewed_until,enabled=:enabled,primary_source=:primary_source,
        auto_publish=:auto_publish,interval_seconds=:interval_seconds,delay_seconds=:delay_seconds,next_due=now()
    """
    if source_id is not None:
        return conn.execute(text(f"""
            UPDATE sources SET {changes} WHERE id=:id AND host=:host RETURNING id
        """), values).scalar()
    conflict = "DO NOTHING" if bootstrap else f"DO UPDATE SET {changes}"
    return conn.execute(text(f"""
        INSERT INTO sources(host,entry_url,path_prefix,allowed_path_prefixes,organization,
            organization_type,policy_url,policy_notes,policy_status,reviewed_until,enabled,primary_source,
            auto_publish,interval_seconds,delay_seconds)
        VALUES (:host,:entry_url,(CAST(:allowed_path_prefixes AS text[]))[1],:allowed_path_prefixes,
            :organization,:organization_type,:policy_url,:policy_notes,:policy_status,:reviewed_until,:enabled,
            :primary_source,:auto_publish,:interval_seconds,:delay_seconds)
        ON CONFLICT(host) {conflict} RETURNING id
    """), values).scalar()
