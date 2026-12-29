"""Hacker News Algolia API adapter (high-signal stories filtered by min_points & keywords)."""

from __future__ import annotations

import json
import time
from urllib.parse import urlencode

from src.fetcher.adapters.base import BaseSourceAdapter, http_get_text, utc_now_iso
from src.fetcher.dedup import make_article_id, make_dedup_key
from src.shared.schemas import TaskMessage

HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search"


def parse_hn_hits(
    payload: dict,
    *,
    target_date: str,
    category_hint: str = "ai",
    min_points: int = 100,
    max_items: int = 10,
    keywords: tuple[str, ...] = (),
) -> list[TaskMessage]:
    now_iso = utc_now_iso()
    kw_lower = tuple(k.lower() for k in keywords if k.strip())
    results: list[TaskMessage] = []

    for hit in payload.get("hits") or []:
        if len(results) >= max_items:
            break
        title = str(hit.get("title") or "").strip()
        points = int(hit.get("points") or 0)
        object_id = str(hit.get("objectID") or "").strip()
        url = str(hit.get("url") or "").strip() or (
            f"https://news.ycombinator.com/item?id={object_id}" if object_id else ""
        )
        if not title or not url or points < min_points:
            continue

        if kw_lower:
            haystack = f"{title} {url}".lower()
            if not any(kw in haystack for kw in kw_lower):
                continue

        dedup_key = make_dedup_key(url)
        num_comments = int(hit.get("num_comments") or 0)
        results.append(
            TaskMessage(
                id=make_article_id(dedup_key),
                dedup_key=dedup_key,
                url=url,
                title=title,
                source="hacker_news",
                source_type="hacker_news",
                source_category_hint=category_hint,
                source_summary=f"Hacker News: {points} points, {num_comments} comments.",
                score=points,
                published_at=str(hit.get("created_at") or now_iso),
                fetched_at=now_iso,
                target_date=target_date,
            )
        )
    return results


class HackerNewsAdapter(BaseSourceAdapter):
    source_type = "hacker_news"

    def __init__(
        self,
        *,
        min_points: int = 100,
        max_items: int = 12,
        lookback_hours: int = 36,
        keywords: tuple[str, ...] = (),
        category_hint: str = "ai",
        timeout_sec: int = 15,
    ) -> None:
        self.min_points = min_points
        self.max_items = max_items
        self.lookback_hours = lookback_hours
        self.keywords = keywords
        self.category_hint = category_hint
        self.timeout_sec = timeout_sec

    def fetch(self, target_date: str) -> list[TaskMessage]:
        since_ts = int(time.time()) - self.lookback_hours * 3600
        params = urlencode(
            {
                "tags": "story",
                "numericFilters": f"points>={self.min_points},created_at_i>={since_ts}",
                "hitsPerPage": max(50, self.max_items * 4),
            }
        )
        raw = http_get_text(f"{HN_ALGOLIA_URL}?{params}", timeout_sec=self.timeout_sec)
        payload = json.loads(raw)
        return parse_hn_hits(
            payload,
            target_date=target_date,
            category_hint=self.category_hint,
            min_points=self.min_points,
            max_items=self.max_items,
            keywords=self.keywords,
        )
