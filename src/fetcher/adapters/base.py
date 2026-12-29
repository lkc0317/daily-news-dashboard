"""Base interface and shared HTTP helper for pluggable news source adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from urllib.request import Request, urlopen

from src.shared.schemas import TaskMessage

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (compatible; PersonalNewsDigestBot/1.0; +https://github.com/lkc0317/daily-news-dashboard)"
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def http_get_text(url: str, timeout_sec: int = 15) -> str:
    """Fetch UTF-8 text via stdlib urllib with a polite User-Agent."""
    req = Request(url, headers={"User-Agent": DEFAULT_USER_AGENT})
    with urlopen(req, timeout=timeout_sec) as resp:  # noqa: S310
        charset = resp.headers.get_content_charset() or "utf-8"
        raw = resp.read()
        return raw.decode(charset, errors="replace")


class BaseSourceAdapter(ABC):
    """Unified contract for any news source (RSS, HN, GitHub Trending, JSON API)."""

    source_type: str = "generic"

    @abstractmethod
    def fetch(self, target_date: str) -> list[TaskMessage]:
        """Fetch source entries normalized into TaskMessage objects."""
