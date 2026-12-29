"""Daily digest aggregator: merges items/YYYY-MM-DD/*.json into latest.json & archive/."""

from __future__ import annotations

from collections import Counter
from typing import Any

from src.fetcher.adapters.base import utc_now_iso
from src.shared.config import SourcesConfig
from src.shared.schemas import SCHEMA_VERSION, DailyDigest
from src.shared.storage import StorageBackend


def aggregate_daily_digest(
    storage: StorageBackend,
    sources_cfg: SourcesConfig,
    target_date: str,
    *,
    update_latest: bool = True,
) -> DailyDigest:
    """Aggregate all single-article items for target_date into archive and latest digests."""
    prefix = f"items/{target_date}/"
    keys = [k for k in storage.list_keys(prefix) if k.endswith(".json")]

    articles: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    total_input = 0
    total_output = 0
    total_latency = 0.0
    total_cost = 0.0

    for key in keys:
        item = storage.read_json(key)
        articles.append(item)
        cat = str(item.get("category") or sources_cfg.default_category)
        counts[cat] += 1
        usage = item.get("llm_usage") or {}
        total_input += int(usage.get("input_tokens", 0))
        total_output += int(usage.get("output_tokens", 0))
        total_latency += float(usage.get("latency_sec", 0.0))
        total_cost += float(usage.get("estimated_cost_usd", 0.0))

    # Stable ordering: category then title
    articles.sort(key=lambda a: (str(a.get("category", "")), str(a.get("title", ""))))

    digest = DailyDigest(
        date=target_date,
        generated_at=utc_now_iso(),
        total_articles=len(articles),
        categories=sources_cfg.category_labels,
        category_counts=dict(counts),
        total_usage={
            "input_tokens": total_input,
            "output_tokens": total_output,
            "total_latency_sec": round(total_latency, 4),
            "estimated_cost_usd": round(total_cost, 8),
        },
        articles=articles,
    )
    digest_dict = digest.to_dict()

    archive_path = f"archive/{target_date}.json"
    storage.write_json(archive_path, digest_dict)
    if update_latest:
        storage.write_json("latest.json", digest_dict)

    _update_archive_index(storage, target_date, digest_dict, archive_path)
    return digest


def _update_archive_index(
    storage: StorageBackend,
    target_date: str,
    digest_dict: dict[str, Any],
    archive_path: str,
) -> None:
    index_key = "archive/index.json"
    existing_dates: list[dict[str, Any]] = []
    if storage.exists(index_key):
        raw = storage.read_json(index_key)
        existing_dates = [
            entry for entry in (raw.get("dates") or []) if entry.get("date") != target_date
        ]

    existing_dates.append(
        {
            "date": target_date,
            "total_articles": digest_dict["total_articles"],
            "category_counts": digest_dict["category_counts"],
            "estimated_cost_usd": digest_dict["total_usage"]["estimated_cost_usd"],
            "path": archive_path,
        }
    )
    existing_dates.sort(key=lambda e: str(e.get("date", "")), reverse=True)

    storage.write_json(
        index_key,
        {
            "schema_version": SCHEMA_VERSION,
            "updated_at": utc_now_iso(),
            "dates": existing_dates,
        },
    )
