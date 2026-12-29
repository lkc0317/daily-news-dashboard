"""Batch Fetcher orchestrator & AWS Lambda entrypoint."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from src.fetcher.adapters import (
    BaseSourceAdapter,
    GitHubTrendingAdapter,
    HackerNewsAdapter,
    RSSFeedAdapter,
)
from src.fetcher.dedup import deduplicate_tasks
from src.shared.config import AppConfig, SourcesConfig, load_sources_config
from src.shared.schemas import TaskMessage

logger = logging.getLogger(__name__)


def build_adapters(
    sources_cfg: SourcesConfig,
    *,
    private_rss_feeds: tuple[str, ...] = (),
) -> list[BaseSourceAdapter]:
    """Instantiate all enabled source adapters from sources.yaml and optional private .env feeds."""
    adapters: list[BaseSourceAdapter] = []
    sources = sources_cfg.sources or {}

    hn_cfg = sources.get("hacker_news") or {}
    if hn_cfg.get("enabled", False):
        adapters.append(
            HackerNewsAdapter(
                min_points=int(hn_cfg.get("min_points", 100)),
                max_items=int(hn_cfg.get("max_items", 12)),
                lookback_hours=sources_cfg.lookback_hours,
                keywords=tuple(str(k) for k in (hn_cfg.get("keywords") or [])),
                category_hint=sources_cfg.resolve_category("ai"),
            )
        )

    gh_cfg = sources.get("github_trending") or {}
    if gh_cfg.get("enabled", False):
        adapters.append(
            GitHubTrendingAdapter(
                since=str(gh_cfg.get("since", "daily")),
                max_items=int(gh_cfg.get("max_items", 10)),
                keywords=tuple(str(k) for k in (gh_cfg.get("keywords") or [])),
                category_hint=sources_cfg.resolve_category("ai"),
            )
        )

    rss_by_cat = sources.get("rss_feeds") or {}
    for cat_key, feeds in rss_by_cat.items():
        if not isinstance(feeds, list):
            continue
        resolved_cat = sources_cfg.resolve_category(str(cat_key))
        for feed in feeds:
            if not isinstance(feed, dict) or not feed.get("url"):
                continue
            adapters.append(
                RSSFeedAdapter(
                    name=str(feed.get("name") or "RSS"),
                    url=str(feed["url"]),
                    category_hint=resolved_cat,
                    max_items=int(feed.get("max_items", 2)),
                    include_keywords=tuple(str(k) for k in (feed.get("include_keywords") or [])),
                    exclude_cjk=bool(feed.get("exclude_cjk", False)),
                    apply_global_filters=bool(feed.get("apply_global_filters", False)),
                    global_filters=sources_cfg.filters,
                )
            )

    for idx, url in enumerate(private_rss_feeds, start=1):
        adapters.append(
            RSSFeedAdapter(
                name=f"Private Feed #{idx}",
                url=url,
                category_hint=sources_cfg.resolve_category("interest"),
                max_items=2,
            )
        )

    return adapters


def _balance_round_robin(
    tasks: list[TaskMessage],
    *,
    max_articles: int,
    category_caps: dict[str, int] | None = None,
) -> list[TaskMessage]:
    """Select deduplicated tasks fairly across sources/categories using round-robin."""
    if max_articles <= 0:
        return []

    buckets: dict[str, list[TaskMessage]] = {}
    for task in tasks:
        buckets.setdefault(task.source, []).append(task)

    selected: list[TaskMessage] = []
    cat_counts: dict[str, int] = {}
    source_keys = list(buckets.keys())
    idx = 0

    while len(selected) < max_articles and source_keys:
        next_keys: list[str] = []
        for src in source_keys:
            if len(selected) >= max_articles:
                break
            bucket = buckets[src]
            while bucket:
                candidate = bucket.pop(0)
                cat = candidate.source_category_hint
                cap = category_caps.get(cat) if category_caps else None
                if cap is not None and cat_counts.get(cat, 0) >= cap:
                    continue
                selected.append(candidate)
                cat_counts[cat] = cat_counts.get(cat, 0) + 1
                break
            if bucket:
                next_keys.append(src)
        source_keys = next_keys
        idx += 1

    return selected


def collect_tasks(
    adapters: list[BaseSourceAdapter],
    *,
    target_date: str | None = None,
    max_articles: int = 20,
    category_caps: dict[str, int] | None = None,
) -> tuple[list[TaskMessage], list[str]]:
    """Run all adapters with fault isolation, deduplicate, and balance across sources."""
    date_str = target_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    raw_tasks: list[TaskMessage] = []
    warnings: list[str] = []

    for adapter in adapters:
        label = getattr(adapter, "name", adapter.source_type)
        try:
            fetched = adapter.fetch(target_date=date_str)
            logger.info("fetched source=%s type=%s count=%d", label, adapter.source_type, len(fetched))
            raw_tasks.extend(fetched)
        except Exception as exc:  # noqa: BLE001 — isolate single-source failures
            msg = f"source_failed source={label} type={adapter.source_type} error={type(exc).__name__}: {exc}"
            logger.warning(msg)
            warnings.append(msg)

    unique = deduplicate_tasks(raw_tasks)
    balanced = _balance_round_robin(unique, max_articles=max_articles, category_caps=category_caps)
    return balanced, warnings


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:  # noqa: ARG001
    """AWS Lambda entrypoint triggered by EventBridge -> dispatches TaskMessages to SQS."""
    import boto3  # type: ignore[import-not-found]

    config = AppConfig.from_env(load_dotenv=False)
    sources_cfg = load_sources_config(config.sources_config_path)
    adapters = build_adapters(sources_cfg, private_rss_feeds=config.private_rss_feeds)
    max_cap = min(config.max_articles_per_run, sources_cfg.max_articles_per_run)
    category_caps = {k: v.max_per_day for k, v in sources_cfg.categories.items()}
    tasks, warnings = collect_tasks(adapters, max_articles=max_cap, category_caps=category_caps)

    sqs = boto3.client("sqs", region_name=config.aws_region)
    sent = 0
    for task in tasks:
        sqs.send_message(
            QueueUrl=config.sqs_queue_url,
            MessageBody=json.dumps(task.to_dict(), ensure_ascii=False),
        )
        sent += 1

    return {"statusCode": 200, "sent": sent, "warnings": warnings}
