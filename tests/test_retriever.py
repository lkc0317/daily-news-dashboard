"""Offline unit tests for the lightweight RAG retrieval layer."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.shared.config import AppConfig
from src.shared.retriever import KeywordRetriever, VectorRetriever, create_retriever
from src.shared.storage import LocalStorage


def _seed_storage(storage: LocalStorage) -> None:
    day1 = {
        "schema_version": "1.0",
        "date": "2026-12-28",
        "total_articles": 2,
        "categories": {
            "ai": "AI",
            "engineering": "Engineering",
            "hk_apac_tech": "HK / APAC Tech",
            "interest": "Football",
        },
        "articles": [
            {
                "id": "a1",
                "title": "Cloudflare DNS Outage Post-mortem",
                "source": "Cloudflare Blog",
                "category": "engineering",
                "tags": ["DNS", "Post-mortem", "Reliability"],
                "summary": "深入解析 DNS 快取失效與高併發回退策略。",
                "key_points": ["根因為快取 TTL 邊界條件"],
                "url": "https://blog.cloudflare.com/dns-postmortem",
            },
            {
                "id": "a2",
                "title": "Pressing Traps in Modern Football",
                "source": "Football Analysis",
                "category": "interest",
                "tags": ["Football", "Tactics"],
                "summary": "分析高位壓迫三角形與反擊空間。",
                "key_points": ["中場三角站位"],
                "url": "https://example-football.org/pressing",
            },
        ],
    }
    day2 = {
        "schema_version": "1.0",
        "date": "2026-12-29",
        "total_articles": 2,
        "categories": {
            "ai": "AI",
            "engineering": "Engineering",
            "hk_apac_tech": "HK / APAC Tech",
            "interest": "Football",
        },
        "articles": [
            {
                "id": "b1",
                "title": "DeepSeek Agent Router Release",
                "source": "github_trending",
                "category": "ai",
                "tags": ["Agent", "LLM", "Open-Source"],
                "summary": "輕量化開源 AI Agent 路由工具。",
                "key_points": ["支援多模型切換與成本紀錄"],
                "url": "https://github.com/example/agent-router",
            },
            {
                "id": "b2",
                "title": "AWS Lambda ap-east-1 Update",
                "source": "AWS What's New",
                "category": "hk_apac_tech",
                "tags": ["AWS", "Serverless", "Hong Kong"],
                "summary": "香港區新增 Lambda 與 SQS 整合更新。",
                "key_points": ["ap-east-1 支援"],
                "url": "https://aws.amazon.com/about-aws/whats-new/ap-east-1",
            },
        ],
    }
    storage.write_json("archive/2026-12-28.json", day1)
    storage.write_json("archive/2026-12-29.json", day2)
    storage.write_json("latest.json", day2)
    storage.write_json(
        "archive/index.json",
        {
            "schema_version": "1.0",
            "dates": [
                {"date": "2026-12-29", "path": "archive/2026-12-29.json"},
                {"date": "2026-12-28", "path": "archive/2026-12-28.json"},
            ],
        },
    )


class TestKeywordRetriever(unittest.TestCase):
    def test_get_today_all_and_filtered_by_category(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalStorage(Path(tmp))
            _seed_storage(storage)
            retriever = KeywordRetriever(storage)

            all_today = retriever.get_today()
            self.assertEqual(all_today["total_articles"], 2)

            only_ai = retriever.get_today(category="ai")
            self.assertEqual(only_ai["total_articles"], 1)
            self.assertEqual(only_ai["articles"][0]["id"], "b1")

    def test_search_by_keyword_tag_category_and_date_range(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalStorage(Path(tmp))
            _seed_storage(storage)
            retriever = KeywordRetriever(storage)

            by_kw = retriever.search("Cloudflare DNS")
            self.assertEqual(len(by_kw), 1)
            self.assertEqual(by_kw[0].article["id"], "a1")

            by_tag = retriever.search(tag="serverless")
            self.assertEqual(len(by_tag), 1)
            self.assertEqual(by_tag[0].article["id"], "b2")
            today = retriever.get_today()
            self.assertIn(by_tag[0].article["category"], today["categories"])

            by_date = retriever.search(date_from="2026-12-29", date_to="2026-12-29")
            self.assertEqual({r.article["id"] for r in by_date}, {"b1", "b2"})

            by_cat_empty = retriever.search("Cloudflare", category="interest")
            self.assertEqual(by_cat_empty, [])

    def test_get_today_missing_latest_returns_empty_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalStorage(Path(tmp))
            retriever = KeywordRetriever(storage)
            self.assertEqual(retriever.get_today()["total_articles"], 0)

    def test_vector_retriever_requires_pinned_embedding_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalStorage(Path(tmp))
            with self.assertRaises(ValueError):
                VectorRetriever(storage=storage, embedding_model="")

            cfg = AppConfig(retriever_backend="vector", embedding_model="text-embedding-3-small")
            retriever = create_retriever(cfg, storage)
            self.assertIsInstance(retriever, VectorRetriever)
            with self.assertRaises(NotImplementedError):
                retriever.search("test")


if __name__ == "__main__":
    unittest.main()
