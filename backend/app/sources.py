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


def save_source(conn, source, *, bootstrap=False, source_id=None, insert_only=False):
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
    conflict = "DO NOTHING" if insert_only else f"DO UPDATE SET {changes}"
    if bootstrap:
        conflict = """
            DO UPDATE SET
                managed_by_catalog=true,
                entry_url=excluded.entry_url,path_prefix=excluded.path_prefix,
                allowed_path_prefixes=excluded.allowed_path_prefixes,organization=excluded.organization,
                organization_type=excluded.organization_type,policy_url=excluded.policy_url,
                policy_notes=excluded.policy_notes,policy_status=excluded.policy_status,
                reviewed_until=excluded.reviewed_until,primary_source=excluded.primary_source,
                interval_seconds=excluded.interval_seconds,delay_seconds=excluded.delay_seconds,
                enabled=excluded.policy_status='approved'
                    AND coalesce(sources.enabled_override,excluded.enabled),
                auto_publish=excluded.primary_source
                    AND coalesce(sources.auto_publish_override,excluded.auto_publish),
                next_due=CASE WHEN excluded.entry_url IS DISTINCT FROM sources.entry_url
                    OR (NOT sources.enabled AND excluded.policy_status='approved'
                        AND coalesce(sources.enabled_override,excluded.enabled)) THEN now()
                    ELSE sources.next_due END
            WHERE sources.managed_by_catalog OR (
                sources.policy_status='pending' AND NOT sources.enabled AND NOT sources.auto_publish
                AND sources.entry_url=excluded.entry_url AND sources.policy_url=excluded.policy_url
                AND sources.policy_notes=excluded.policy_notes AND sources.organization=excluded.organization
            )
        """
    return conn.execute(text(f"""
        INSERT INTO sources(host,entry_url,path_prefix,allowed_path_prefixes,organization,
            organization_type,policy_url,policy_notes,policy_status,reviewed_until,enabled,primary_source,
            auto_publish,interval_seconds,delay_seconds,managed_by_catalog)
        VALUES (:host,:entry_url,(CAST(:allowed_path_prefixes AS text[]))[1],:allowed_path_prefixes,
            :organization,:organization_type,:policy_url,:policy_notes,:policy_status,:reviewed_until,:enabled,
            :primary_source,:auto_publish,:interval_seconds,:delay_seconds,:bootstrap)
        ON CONFLICT(host) {conflict} RETURNING id
    """), values | {"bootstrap": bootstrap}).scalar()


def source_settings_audit(conn, source, enabled, auto_publish, reason):
    if (source["enabled"], source["auto_publish"]) == (enabled, auto_publish):
        return
    if reason is None or not 3 <= len(reason.strip()) <= 500:
        raise ValueError("A reason is required to change source activation or automatic publication")
    conn.execute(text("""
        INSERT INTO source_settings_audit(source_id,reason,enabled_before,enabled_after,
            auto_publish_before,auto_publish_after)
        VALUES (:id,:reason,:old_enabled,:enabled,:old_publish,:publish)
    """), {"id": source["id"], "reason": reason.strip(), "old_enabled": source["enabled"],
           "enabled": enabled, "old_publish": source["auto_publish"], "publish": auto_publish})
    conn.execute(text("""
        UPDATE sources SET
            enabled_override=CASE WHEN enabled<>:enabled THEN :enabled ELSE enabled_override END,
            auto_publish_override=CASE WHEN auto_publish<>:publish THEN :publish ELSE auto_publish_override END,
            next_due=CASE WHEN NOT enabled AND :enabled THEN now() ELSE next_due END,
            enabled=:enabled,auto_publish=:publish WHERE id=:id
    """), {"id": source["id"], "enabled": enabled, "publish": auto_publish})
