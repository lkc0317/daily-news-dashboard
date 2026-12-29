"""Local end-to-end simulator: Fetcher -> Simulated SQS/Retry/DLQ -> Worker -> Aggregator.

Usage:
  # Offline zero-cost dry-run with sample multi-source fixtures + simulated DLQ poison message
  python scripts/run_local.py --mock-llm --offline-fixtures --simulate-dlq

  # Fetch live RSS/HN/GitHub sources, summarize with mock LLM (zero LLM cost)
  python scripts/run_local.py --mock-llm

  # Fetch live sources and summarize with real DeepSeek/OpenAI-compatible API (.env required)
  python scripts/run_local.py --live-llm
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

# Ensure repo root is on sys.path when invoked as `python scripts/run_local.py`
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.fetcher.adapters.base import utc_now_iso
from src.fetcher.dedup import make_article_id, make_dedup_key
from src.fetcher.handler import build_adapters, collect_tasks
from src.shared.config import AppConfig, load_sources_config
from src.shared.llm_client import create_llm_client
from src.shared.schemas import TaskMessage
from src.shared.storage import LocalStorage
from src.worker.aggregator import aggregate_daily_digest
from src.worker.handler import process_task

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("run_local")


def build_offline_fixtures(target_date: str) -> list[TaskMessage]:
    """Deterministic multi-source sample tasks covering all categories for zero-network tests."""
    now_iso = utc_now_iso()
    raw_items = [
        (
            "https://github.com/example-org/agent-router",
            "example-org/agent-router",
            "github_trending",
            "github_trending",
            "ai",
            "Lightweight multi-provider AI agent router written in Python.",
        ),
        (
            "https://blog.cloudflare.com/example-postmortem/",
            "Cloudflare Incident Post-mortem: DNS Cache Edge Case",
            "Cloudflare Blog",
            "rss",
            "engineering",
            "Detailed analysis of a transient DNS caching regression and mitigation steps.",
        ),
        (
            "https://feeds.bbci.co.uk/news/technology/example",
            "BBC Technology: Global Semiconductor Supply Update",
            "BBC News - Technology",
            "rss",
            "global_news",
            "New chip packaging capacity comes online across Europe and Asia.",
        ),
        (
            "https://aws.amazon.com/about-aws/whats-new/example-ap-east-1/",
            "AWS announces expanded serverless support in ap-east-1 (Hong Kong)",
            "AWS What's New (ap-east-1 / Hong Kong)",
            "rss",
            "hk_apac_tech",
            "Hong Kong region adds updated Lambda runtime and SQS integration options.",
        ),
        (
            "https://hackaday.com/example-esp32-eink/",
            "ESP32-Powered E-Ink Daily Desk Dashboard",
            "Hackaday",
            "rss",
            "hardware_oss",
            "Ultra-low-power Wi-Fi e-paper status display running on a single LiPo cell.",
        ),
        (
            "https://example-football.org/tactical-pressing-guide",
            "Football Tactical Analysis: Rest Defense & High Pressing Traps",
            "Football Analysis",
            "rss",
            "interest",
            "How modern teams use staggered midfield pressing triangles to force turnovers.",
        ),
    ]
    tasks: list[TaskMessage] = []
    for url, title, source, source_type, cat, summary in raw_items:
        dk = make_dedup_key(url)
        tasks.append(
            TaskMessage(
                id=make_article_id(dk),
                dedup_key=dk,
                url=url,
                title=title,
                source=source,
                source_type=source_type,
                source_category_hint=cat,
                source_summary=summary,
                published_at=now_iso,
                fetched_at=now_iso,
                target_date=target_date,
            )
        )
    return tasks


def run_simulated_sqs_queue(
    tasks: list[TaskMessage],
    *,
    worker_fn: Callable[[TaskMessage], tuple[Any, bool]],
    max_receive_count: int = 2,
) -> dict[str, Any]:
    """Simulate SQS FIFO/Standard retry semantics and Dead-Letter Queue (DLQ) routing."""
    queue: deque[tuple[TaskMessage, int]] = deque((t, 0) for t in tasks)
    succeeded = 0
    cached = 0
    dlq_records: list[dict[str, Any]] = []

    while queue:
        task, attempts = queue.popleft()
        attempts += 1
        try:
            _, hit = worker_fn(task)
            succeeded += 1
            if hit:
                cached += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "worker_failed id=%s attempt=%d/%d error=%s: %s",
                task.id,
                attempts,
                max_receive_count,
                type(exc).__name__,
                exc,
            )
            if attempts < max_receive_count:
                queue.append((task, attempts))
            else:
                dlq_records.append(
                    {
                        "id": task.id,
                        "url": task.url,
                        "title": task.title,
                        "source": task.source,
                        "attempts": attempts,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                        "failed_at": utc_now_iso(),
                    }
                )

    return {"succeeded": succeeded, "cached": cached, "dlq": dlq_records}


def main() -> int:
    parser = argparse.ArgumentParser(description="Local dry-run simulator for Personal News Intelligence Hub")
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--mock-llm", action="store_true", help="Use zero-cost deterministic Mock LLM")
    mode_group.add_argument("--live-llm", action="store_true", help="Use real OpenAI-compatible LLM from .env")
    parser.add_argument("--offline-fixtures", action="store_true", help="Use built-in sample tasks (no network fetch)")
    parser.add_argument("--simulate-dlq", action="store_true", help="Inject one poison task to verify retry -> DLQ")
    parser.add_argument("--max-articles", type=int, default=None, help="Override MAX_ARTICLES_PER_RUN")
    parser.add_argument("--date", type=str, default=None, help="Target date YYYY-MM-DD (default: UTC today)")
    parser.add_argument("--no-cache", action="store_true", help="Ignore existing items/<date>/<id>.json cache")
    args = parser.parse_args()

    use_mock = not args.live_llm
    target_date = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    config = AppConfig.from_env(load_dotenv=True)
    sources_cfg = load_sources_config(config.sources_config_path)
    storage = LocalStorage(base_dir=config.local_data_dir)
    llm_client = create_llm_client(config, mock=use_mock)

    max_cap = args.max_articles if args.max_articles is not None else min(
        config.max_articles_per_run, sources_cfg.max_articles_per_run
    )

    if args.offline_fixtures:
        tasks = build_offline_fixtures(target_date)[:max_cap]
        warnings: list[str] = []
        getter = lambda _url, _timeout: (_ for _ in ()).throw(RuntimeError("offline_fixture_mode"))
    else:
        adapters = build_adapters(sources_cfg, private_rss_feeds=config.private_rss_feeds)
        category_caps = {k: v.max_per_day for k, v in sources_cfg.categories.items()}
        tasks, warnings = collect_tasks(
            adapters,
            target_date=target_date,
            max_articles=max_cap,
            category_caps=category_caps,
        )
        from src.fetcher.adapters.base import http_get_text

        getter = http_get_text

    poison_id = "__poison_dlq_test__"
    if args.simulate_dlq:
        now_iso = utc_now_iso()
        tasks.append(
            TaskMessage(
                id=poison_id,
                dedup_key="https://invalid.local/poison-test",
                url="https://invalid.local/poison-test",
                title="[Simulated Poison Message]",
                source="dlq_simulator",
                source_type="simulator",
                source_category_hint=sources_cfg.default_category,
                source_summary="Injected to test SQS retry -> DLQ flow.",
                published_at=now_iso,
                fetched_at=now_iso,
                target_date=target_date,
            )
        )

    def _handle(task: TaskMessage) -> tuple[Any, bool]:
        if task.id == poison_id:
            raise RuntimeError("Simulated downstream LLM failure")
        return process_task(
            task,
            storage=storage,
            llm_client=llm_client,
            sources_cfg=sources_cfg,
            max_article_chars=config.max_article_chars,
            max_output_tokens=config.llm_max_output_tokens,
            getter=getter,
            skip_if_cached=not args.no_cache,
        )

    queue_result = run_simulated_sqs_queue(tasks, worker_fn=_handle, max_receive_count=2)

    if queue_result["dlq"]:
        storage.write_json(
            f"dlq/{target_date}.json",
            {"date": target_date, "count": len(queue_result["dlq"]), "messages": queue_result["dlq"]},
        )

    digest = aggregate_daily_digest(storage, sources_cfg, target_date, update_latest=True)

    print("\n=== Local Pipeline Summary ===")
    print(f"Date            : {digest.date}")
    print(f"Mode            : {'MOCK LLM' if use_mock else 'LIVE LLM'}")
    print(f"Source warnings : {len(warnings)}")
    print(f"Queue succeeded : {queue_result['succeeded']} (cache hits: {queue_result['cached']})")
    print(f"Queue DLQ       : {len(queue_result['dlq'])}")
    print(f"Total articles  : {digest.total_articles}")
    print(f"Category counts : {digest.category_counts}")
    print(f"Total usage     : {digest.total_usage}")
    print(f"Output digest   : {Path(config.local_data_dir) / 'latest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
