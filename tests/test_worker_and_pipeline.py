"""Offline unit tests for Worker extraction fallback, cache idempotency, DLQ, and aggregation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.run_local import run_simulated_sqs_queue
from src.shared.config import load_sources_config
from src.shared.llm_client import MockLLMClient
from src.shared.pricing import estimate_cost_usd
from src.shared.schemas import TaskMessage
from src.shared.storage import LocalStorage
from src.worker.aggregator import aggregate_daily_digest
from src.worker.extractor import extract_task_content
from src.worker.handler import process_task


def _make_task(
    *,
    task_id: str = "abc123def4567890",
    dedup_key: str = "https://example.com/post",
    url: str = "https://example.com/post",
    title: str = "Cloudflare DNS Postmortem",
    category: str = "engineering",
) -> TaskMessage:
    return TaskMessage(
        id=task_id,
        dedup_key=dedup_key,
        url=url,
        title=title,
        source="cloudflare_blog",
        source_type="rss",
        source_category_hint=category,
        source_summary="Short summary from RSS feed.",
        published_at="2026-12-29T08:00:00Z",
        fetched_at="2026-12-29T09:00:00Z",
        target_date="2026-12-29",
    )


class TestPricingAndConfig(unittest.TestCase):
    def test_pricing_estimate(self) -> None:
        cost = estimate_cost_usd("deepseek-chat", input_tokens=1_000_000, output_tokens=1_000_000)
        self.assertAlmostEqual(cost, 1.37, places=4)
        self.assertEqual(estimate_cost_usd("mock-llm", 5000, 1000), 0.0)

    def test_dynamic_categories_loaded_from_yaml(self) -> None:
        cfg = load_sources_config("config/sources.yaml")
        self.assertIn("global_news", cfg.categories)
        self.assertIn("interest", cfg.categories)
        self.assertEqual(cfg.resolve_category("nonexistent"), cfg.default_category)


class TestExtractor(unittest.TestCase):
    def test_403_falls_back_to_title_and_summary(self) -> None:
        task = _make_task()

        def _fail(url: str, timeout: int) -> str:
            raise PermissionError("HTTP 403 Forbidden")

        extracted = extract_task_content(task, getter=_fail)
        self.assertTrue(extracted.content_fallback)
        self.assertIn(task.title, extracted.text)
        self.assertIn(task.source_summary, extracted.text)

    def test_github_task_fetches_raw_readme(self) -> None:
        task = _make_task(
            dedup_key="github:acme/ai-tool",
            url="https://github.com/acme/ai-tool",
            title="acme/ai-tool",
            category="ai",
        )
        seen_urls: list[str] = []

        def _fake_get(url: str, timeout: int) -> str:
            seen_urls.append(url)
            return "# AI Tool\n" + ("Detailed README content for testing. " * 10)

        extracted = extract_task_content(task, getter=_fake_get)
        self.assertFalse(extracted.content_fallback)
        self.assertTrue(seen_urls[0].startswith("https://raw.githubusercontent.com/acme/ai-tool/"))


class TestWorkerQueueAndAggregator(unittest.TestCase):
    def test_worker_idempotent_cache_and_aggregator_output(self) -> None:
        cfg = load_sources_config("config/sources.yaml")
        llm = MockLLMClient()
        task = _make_task()

        def _getter(url: str, timeout: int) -> str:
            return "<html><body><article>" + ("Useful engineering detail. " * 15) + "</article></body></html>"

        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalStorage(Path(tmp))
            first, hit1 = process_task(
                task,
                storage=storage,
                llm_client=llm,
                sources_cfg=cfg,
                getter=_getter,
            )
            second, hit2 = process_task(
                task,
                storage=storage,
                llm_client=llm,
                sources_cfg=cfg,
                getter=_getter,
            )
            self.assertFalse(hit1)
            self.assertTrue(hit2)
            self.assertEqual(first.id, second.id)
            self.assertEqual(first.category, "engineering")

            digest = aggregate_daily_digest(storage, cfg, "2026-12-29")
            self.assertEqual(digest.total_articles, 1)
            self.assertEqual(digest.category_counts, {"engineering": 1})
            self.assertIn("global_news", digest.categories)
            self.assertTrue(storage.exists("latest.json"))
            self.assertTrue(storage.exists("archive/2026-12-29.json"))
            self.assertTrue(storage.exists("archive/index.json"))

    def test_simulated_sqs_retries_then_routes_to_dlq(self) -> None:
        good = _make_task(task_id="good1")
        bad = _make_task(task_id="bad1", url="https://bad.local/x")
        attempts_by_id: dict[str, int] = {}

        def _worker(task: TaskMessage):
            attempts_by_id[task.id] = attempts_by_id.get(task.id, 0) + 1
            if task.id == "bad1":
                raise RuntimeError("boom")
            return task, False

        result = run_simulated_sqs_queue([good, bad], worker_fn=_worker, max_receive_count=2)
        self.assertEqual(result["succeeded"], 1)
        self.assertEqual(len(result["dlq"]), 1)
        self.assertEqual(result["dlq"][0]["id"], "bad1")
        self.assertEqual(attempts_by_id["bad1"], 2)


if __name__ == "__main__":
    unittest.main()
