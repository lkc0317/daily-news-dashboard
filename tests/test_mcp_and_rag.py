"""Offline unit tests for MCP tool functions and RAG prompt grounding."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.query_rag import build_rag_prompt, format_citations
from src.mcp.server import get_today_news, search_news
from src.shared.retriever import KeywordRetriever
from src.shared.storage import LocalStorage


def _seed(storage: LocalStorage) -> None:
    digest = {
        "schema_version": "1.0",
        "date": "2026-12-29",
        "total_articles": 2,
        "categories": {"ai": "AI", "engineering": "Engineering"},
        "articles": [
            {
                "id": "x1",
                "title": "Claude Desktop Device Check Tool",
                "source": "hacker_news",
                "category": "ai",
                "tags": ["Claude", "Security"],
                "summary": "檢查本機是否執行過隱藏裝置驗證。",
                "key_points": ["僅讀取本機紀錄"],
                "url": "https://github.com/example/check",
            },
            {
                "id": "x2",
                "title": "Cloudflare DNS Postmortem",
                "source": "Cloudflare Blog",
                "category": "engineering",
                "tags": ["DNS", "Post-mortem"],
                "summary": "高併發 DNS 快取復盤報告。",
                "key_points": ["TTL 設定調整"],
                "url": "https://blog.cloudflare.com/dns",
            },
        ],
    }
    storage.write_json("latest.json", digest)
    storage.write_json("archive/2026-12-29.json", digest)
    storage.write_json(
        "archive/index.json",
        {"schema_version": "1.0", "dates": [{"date": "2026-12-29", "path": "archive/2026-12-29.json"}]},
    )


class TestMcpAndRag(unittest.TestCase):
    def test_mcp_tools_return_expected_payloads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalStorage(Path(tmp))
            _seed(storage)
            retriever = KeywordRetriever(storage)

            today = get_today_news(category="ai", retriever=retriever)
            self.assertEqual(today["total_articles"], 1)
            self.assertEqual(today["articles"][0]["id"], "x1")

            hits = search_news(query="Cloudflare", top_k=50, retriever=retriever)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["id"], "x2")
            self.assertEqual(hits[0]["date"], "2026-12-29")

            # Invalid top_k safely falls back to default (5) instead of raising
            fallback_hits = search_news(query="", top_k="invalid", retriever=retriever)  # type: ignore[arg-type]
            self.assertEqual(len(fallback_hits), 2)
            none_hits = search_news(query="", top_k=None, retriever=retriever)  # type: ignore[arg-type]
            self.assertEqual(len(none_hits), 2)

    def test_rag_prompt_wraps_untrusted_context_and_formats_citations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = LocalStorage(Path(tmp))
            _seed(storage)
            retriever = KeywordRetriever(storage)

            results = retriever.search("Claude", top_k=3)
            prompt = build_rag_prompt("Claude Desktop 發生什麼事？", results)
            self.assertIn("<retrieved_articles>", prompt)
            self.assertIn("</retrieved_articles>", prompt)
            self.assertIn("Claude Desktop Device Check Tool", prompt)

            citations = format_citations(results)
            self.assertEqual(len(citations), 1)
            self.assertEqual(citations[0]["index"], 1)
            self.assertEqual(citations[0]["url"], "https://github.com/example/check")

    def test_rag_prompt_handles_empty_results(self) -> None:
        prompt = build_rag_prompt("不存在的主題", [])
        self.assertIn("No matching articles found", prompt)


if __name__ == "__main__":
    unittest.main()
