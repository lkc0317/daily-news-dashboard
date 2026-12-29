"""Pluggable source adapters registry."""

from src.fetcher.adapters.base import BaseSourceAdapter
from src.fetcher.adapters.github_trending import GitHubTrendingAdapter
from src.fetcher.adapters.hacker_news import HackerNewsAdapter
from src.fetcher.adapters.json_api import JsonApiAdapter
from src.fetcher.adapters.rss import RSSFeedAdapter

__all__ = [
    "BaseSourceAdapter",
    "GitHubTrendingAdapter",
    "HackerNewsAdapter",
    "JsonApiAdapter",
    "RSSFeedAdapter",
]
