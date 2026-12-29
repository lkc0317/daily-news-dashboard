"""Unified JSON data schemas matching docs/SCHEMA.md (v1.0)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SCHEMA_VERSION = "1.0"


@dataclass
class TaskMessage:
    id: str
    dedup_key: str
    url: str
    title: str
    source: str
    source_type: str
    source_category_hint: str
    source_summary: str
    published_at: str
    fetched_at: str
    target_date: str
    score: int = 0
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskMessage":
        return cls(
            schema_version=str(data.get("schema_version", SCHEMA_VERSION)),
            id=str(data["id"]),
            dedup_key=str(data["dedup_key"]),
            url=str(data["url"]),
            title=str(data["title"]),
            source=str(data["source"]),
            source_type=str(data.get("source_type", "rss")),
            source_category_hint=str(data.get("source_category_hint", "")),
            source_summary=str(data.get("source_summary", "")),
            score=int(data.get("score", 0)),
            published_at=str(data.get("published_at", "")),
            fetched_at=str(data.get("fetched_at", "")),
            target_date=str(data.get("target_date", "")),
        )


@dataclass
class LLMUsage:
    model: str
    input_tokens: int
    output_tokens: int
    latency_sec: float
    estimated_cost_usd: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LLMUsage":
        return cls(
            model=str(data.get("model", "")),
            input_tokens=int(data.get("input_tokens", 0)),
            output_tokens=int(data.get("output_tokens", 0)),
            latency_sec=round(float(data.get("latency_sec", 0.0)), 4),
            estimated_cost_usd=round(float(data.get("estimated_cost_usd", 0.0)), 8),
        )


@dataclass
class ArticleSummary:
    id: str
    dedup_key: str
    url: str
    title: str
    source: str
    category: str
    tags: list[str]
    summary: str
    key_points: list[str]
    content_fallback: bool
    published_at: str
    fetched_at: str
    llm_usage: LLMUsage
    source_type: str = "rss"
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["llm_usage"] = self.llm_usage.to_dict()
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ArticleSummary":
        return cls(
            schema_version=str(data.get("schema_version", SCHEMA_VERSION)),
            id=str(data["id"]),
            dedup_key=str(data.get("dedup_key", data["url"])),
            url=str(data["url"]),
            title=str(data["title"]),
            source=str(data.get("source", "")),
            source_type=str(data.get("source_type", "rss")),
            category=str(data.get("category", "")),
            tags=[str(t) for t in (data.get("tags") or [])],
            summary=str(data.get("summary", "")),
            key_points=[str(p) for p in (data.get("key_points") or [])],
            content_fallback=bool(data.get("content_fallback", False)),
            published_at=str(data.get("published_at", "")),
            fetched_at=str(data.get("fetched_at", "")),
            llm_usage=LLMUsage.from_dict(data.get("llm_usage") or {}),
        )


@dataclass
class DailyDigest:
    date: str
    generated_at: str
    total_articles: int
    categories: dict[str, str]
    category_counts: dict[str, int]
    total_usage: dict[str, Any]
    articles: list[dict[str, Any]] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
