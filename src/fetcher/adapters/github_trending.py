"""GitHub Trending HTML scraper adapter (normalizes repos into TaskMessage)."""

from __future__ import annotations

import re

from src.fetcher.adapters.base import BaseSourceAdapter, http_get_text, utc_now_iso
from src.fetcher.dedup import make_article_id, make_dedup_key
from src.shared.schemas import TaskMessage

_STARS_RE = re.compile(r"([\d,]+)")


def parse_github_trending_html(
    html_text: str,
    *,
    target_date: str,
    category_hint: str = "ai",
    max_items: int = 10,
    keywords: tuple[str, ...] = (),
) -> list[TaskMessage]:
    """Parse github.com/trending HTML into normalized TaskMessage items."""
    from bs4 import BeautifulSoup  # lazy import

    soup = BeautifulSoup(html_text, "html.parser")
    now_iso = utc_now_iso()
    kw_lower = tuple(k.lower() for k in keywords if k.strip())
    results: list[TaskMessage] = []

    for article in soup.select("article.Box-row"):
        if len(results) >= max_items:
            break
        link_el = article.select_one("h2 a")
        if not link_el or not link_el.get("href"):
            continue
        repo_path = str(link_el["href"]).strip().lstrip("/")
        if "/" not in repo_path:
            continue

        desc_el = article.select_one("p")
        desc = desc_el.get_text(" ", strip=True) if desc_el else ""
        lang_el = article.select_one("[itemprop='programmingLanguage']")
        lang = lang_el.get_text(strip=True) if lang_el else ""
        stars_today_el = article.select_one("span.d-inline-block.float-sm-right")
        stars_text = stars_today_el.get_text(" ", strip=True) if stars_today_el else ""
        match = _STARS_RE.search(stars_text)
        score = int(match.group(1).replace(",", "")) if match else 0

        if kw_lower:
            haystack = f"{repo_path} {desc} {lang}".lower()
            if not any(kw in haystack for kw in kw_lower):
                continue

        url = f"https://github.com/{repo_path}"
        dedup_key = make_dedup_key(url)
        summary_parts = [p for p in [desc, f"Language: {lang}" if lang else "", stars_text] if p]
        results.append(
            TaskMessage(
                id=make_article_id(dedup_key),
                dedup_key=dedup_key,
                url=url,
                title=repo_path,
                source="github_trending",
                source_type="github_trending",
                source_category_hint=category_hint,
                source_summary=" | ".join(summary_parts)[:500],
                score=score,
                published_at=now_iso,
                fetched_at=now_iso,
                target_date=target_date,
            )
        )
    return results


class GitHubTrendingAdapter(BaseSourceAdapter):
    source_type = "github_trending"

    def __init__(
        self,
        *,
        since: str = "daily",
        max_items: int = 10,
        keywords: tuple[str, ...] = (),
        category_hint: str = "ai",
        timeout_sec: int = 15,
    ) -> None:
        self.since = since
        self.max_items = max_items
        self.keywords = keywords
        self.category_hint = category_hint
        self.timeout_sec = timeout_sec

    def fetch(self, target_date: str) -> list[TaskMessage]:
        url = f"https://github.com/trending?since={self.since}"
        html_text = http_get_text(url, timeout_sec=self.timeout_sec)
        return parse_github_trending_html(
            html_text,
            target_date=target_date,
            category_hint=self.category_hint,
            max_items=self.max_items,
            keywords=self.keywords,
        )
