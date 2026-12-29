"""Offline unit tests for deduplication, RSS/Atom/HN/GitHub adapters, and Google News filters."""

from __future__ import annotations

import unittest

from src.fetcher.adapters.base import BaseSourceAdapter
from src.fetcher.adapters.github_trending import parse_github_trending_html
from src.fetcher.adapters.hacker_news import parse_hn_hits
from src.fetcher.adapters.rss import parse_feed_xml
from src.fetcher.dedup import deduplicate_tasks, make_article_id, make_dedup_key, normalize_url
from src.fetcher.handler import collect_tasks
from src.shared.config import FilterConfig, load_sources_config
from src.shared.schemas import TaskMessage


class _FailingAdapter(BaseSourceAdapter):
    source_type = "broken_source"

    def fetch(self, target_date: str) -> list[TaskMessage]:
        raise RuntimeError("HTTP 429 rate limited")


class _StaticAdapter(BaseSourceAdapter):
    source_type = "static"

    def __init__(self, items: list[TaskMessage]) -> None:
        self._items = items

    def fetch(self, target_date: str) -> list[TaskMessage]:
        return list(self._items)


class TestDedup(unittest.TestCase):
    def test_normalize_url_strips_tracking_and_trailing_slash(self) -> None:
        raw = "https://www.Example.com/blog/post/?utm_source=rss&utm_medium=feed&b=2&fbclid=xyz&a=1#top"
        self.assertEqual(normalize_url(raw), "https://example.com/blog/post?a=1&b=2")

    def test_github_repo_dedup_key_is_canonical(self) -> None:
        k1 = make_dedup_key("https://github.com/OpenAI/Swarm/")
        k2 = make_dedup_key("https://github.com/openai/swarm.git?utm_source=hn")
        self.assertEqual(k1, "github:openai/swarm")
        self.assertEqual(k1, k2)
        self.assertEqual(make_article_id(k1), make_article_id(k2))
        self.assertEqual(len(make_article_id(k1)), 16)

    def test_github_non_repo_route_not_treated_as_repo(self) -> None:
        key = make_dedup_key("https://github.com/trending/python")
        self.assertEqual(key, "https://github.com/trending/python")


class TestRSSAndGoogleNewsFilters(unittest.TestCase):
    def test_google_news_triple_layer_filter_blocks_yahoo_hk_tw_cn_and_cjk(self) -> None:
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>AI chip demand surges - Reuters</title>
            <link>https://news.google.com/rss/articles/reuters-1</link>
            <source url="https://www.reuters.com">Reuters</source>
            <description>Global semiconductor update.</description>
          </item>
          <item>
            <title>Tech rally continues - Yahoo Finance</title>
            <link>https://finance.yahoo.com/news/tech-rally</link>
            <source url="https://finance.yahoo.com">Yahoo Finance</source>
            <description>Should be blocked by domain and source name.</description>
          </item>
          <item>
            <title>HK tech policy update - HK01</title>
            <link>https://news.google.com/rss/articles/hk01-1</link>
            <source url="https://www.hk01.com">HK01</source>
            <description>Should be blocked by global filters.</description>
          </item>
          <item>
            <title>人工智能最新突破 - Unknown Site</title>
            <link>https://news.google.com/rss/articles/cjk-1</link>
            <source url="https://unknown-new-site.example">Unknown Site</source>
            <description>Should be blocked by CJK title filter.</description>
          </item>
          <item>
            <title>Global Cloud Outage Analysis - BBC News</title>
            <link>https://www.bbc.com/news/technology-123</link>
            <source url="https://www.bbc.com">BBC News</source>
            <description>Should pass cleanly.</description>
          </item>
        </channel></rss>"""

        sources_cfg = load_sources_config("config/sources.yaml")
        items = parse_feed_xml(
            xml,
            source_name="Google News",
            category_hint="global_news",
            target_date="2026-12-29",
            max_items=10,
            exclude_cjk=True,
            global_filters=sources_cfg.filters,
        )
        titles = [i.title for i in items]
        self.assertEqual(
            titles,
            ["AI chip demand surges - Reuters", "Global Cloud Outage Analysis - BBC News"],
        )

    def test_include_keywords_filters_aws_hong_kong_only(self) -> None:
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>AWS Lambda launches feature in us-west-2</title>
            <link>https://aws.amazon.com/about-aws/whats-new/1</link>
            <description>Available in Oregon.</description>
          </item>
          <item>
            <title>AWS SQS expands support in ap-east-1</title>
            <link>https://aws.amazon.com/about-aws/whats-new/2</link>
            <description>Now available in Hong Kong.</description>
          </item>
        </channel></rss>"""

        items = parse_feed_xml(
            xml,
            source_name="AWS What's New",
            category_hint="hk_apac_tech",
            target_date="2026-12-29",
            max_items=5,
            include_keywords=("ap-east-1", "hong kong"),
        )
        self.assertEqual(len(items), 1)
        self.assertIn("ap-east-1", items[0].title)

    def test_atom_feed_parsing(self) -> None:
        atom = """<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>Spring Boot 4.0 Release Notes</title>
            <link rel="alternate" href="https://spring.io/blog/spring-boot-4"/>
            <summary>Highlights of the new release.</summary>
            <updated>2026-12-29T08:00:00Z</updated>
          </entry>
        </feed>"""

        items = parse_feed_xml(
            atom,
            source_name="Spring Blog",
            category_hint="engineering",
            target_date="2026-12-29",
            max_items=2,
            global_filters=FilterConfig(),
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].url, "https://spring.io/blog/spring-boot-4")


class TestOtherAdaptersAndFaultIsolation(unittest.TestCase):
    def test_hacker_news_adapter_filters_points_and_keywords(self) -> None:
        payload = {
            "hits": [
                {"objectID": "1", "title": "Low score AI post", "url": "https://a.com", "points": 50},
                {"objectID": "2", "title": "Unrelated recipe", "url": "https://b.com", "points": 300},
                {"objectID": "3", "title": "Production LLM Agent Postmortem", "url": "https://c.com", "points": 210},
            ]
        }
        items = parse_hn_hits(
            payload,
            target_date="2026-12-29",
            min_points=100,
            max_items=5,
            keywords=("ai", "llm", "agent"),
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].score, 210)
        self.assertEqual(items[0].source_type, "hacker_news")

    def test_github_trending_parser(self) -> None:
        sample_html = """
        <html><body>
          <article class="Box-row">
            <h2><a href="/cool-org/mcp-helper">cool-org / mcp-helper</a></h2>
            <p>A tiny MCP server toolkit for RAG pipelines.</p>
            <span itemprop="programmingLanguage">Python</span>
            <span class="d-inline-block float-sm-right">1,234 stars today</span>
          </article>
          <article class="Box-row">
            <h2><a href="/other/cooking-app">other / cooking-app</a></h2>
            <p>Recipe organizer.</p>
          </article>
        </body></html>"""
        items = parse_github_trending_html(
            sample_html,
            target_date="2026-12-29",
            max_items=5,
            keywords=("mcp", "rag", "llm"),
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].dedup_key, "github:cool-org/mcp-helper")
        self.assertEqual(items[0].score, 1234)

    def test_collect_tasks_isolates_single_source_failure_and_deduplicates(self) -> None:
        t1 = TaskMessage(
            id="id1",
            dedup_key="github:acme/agent",
            url="https://github.com/acme/agent",
            title="acme/agent",
            source="github_trending",
            source_type="github_trending",
            source_category_hint="ai",
            source_summary="dup 1",
            published_at="2026-12-29T00:00:00Z",
            fetched_at="2026-12-29T00:00:00Z",
            target_date="2026-12-29",
        )
        t2 = TaskMessage.from_dict({**t1.to_dict(), "source": "hacker_news"})
        tasks, warnings = collect_tasks(
            [_FailingAdapter(), _StaticAdapter([t1, t2])],
            target_date="2026-12-29",
            max_articles=10,
        )
        self.assertEqual(len(warnings), 1)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(len(deduplicate_tasks([t1, t2])), 1)

    def test_collect_tasks_round_robin_balances_sources_and_respects_category_caps(self) -> None:
        hn_items = [
            TaskMessage(
                id=f"hn{i}",
                dedup_key=f"https://hn.example/{i}",
                url=f"https://hn.example/{i}",
                title=f"HN {i}",
                source="hacker_news",
                source_type="hacker_news",
                source_category_hint="ai",
                source_summary="",
                published_at="2026-12-29T00:00:00Z",
                fetched_at="2026-12-29T00:00:00Z",
                target_date="2026-12-29",
            )
            for i in range(5)
        ]
        bbc_items = [
            TaskMessage(
                id=f"bbc{i}",
                dedup_key=f"https://bbc.example/{i}",
                url=f"https://bbc.example/{i}",
                title=f"BBC {i}",
                source="bbc",
                source_type="rss",
                source_category_hint="global_news",
                source_summary="",
                published_at="2026-12-29T00:00:00Z",
                fetched_at="2026-12-29T00:00:00Z",
                target_date="2026-12-29",
            )
            for i in range(3)
        ]
        cf_items = [
            TaskMessage(
                id=f"cf{i}",
                dedup_key=f"https://cf.example/{i}",
                url=f"https://cf.example/{i}",
                title=f"CF {i}",
                source="cloudflare",
                source_type="rss",
                source_category_hint="engineering",
                source_summary="",
                published_at="2026-12-29T00:00:00Z",
                fetched_at="2026-12-29T00:00:00Z",
                target_date="2026-12-29",
            )
            for i in range(3)
        ]
        tasks, _ = collect_tasks(
            [_StaticAdapter(hn_items), _StaticAdapter(bbc_items), _StaticAdapter(cf_items)],
            target_date="2026-12-29",
            max_articles=5,
            category_caps={"ai": 1, "global_news": 2, "engineering": 2},
        )
        self.assertEqual(len(tasks), 5)
        counts = {"ai": 0, "global_news": 0, "engineering": 0}
        for t in tasks:
            counts[t.source_category_hint] += 1
        self.assertEqual(counts, {"ai": 1, "global_news": 2, "engineering": 2})


if __name__ == "__main__":
    unittest.main()
