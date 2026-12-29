"""Lightweight retrieval layer decoupled from answering LLMs.

Phase 2 ships KeywordRetriever (zero extra DB cost, reads latest.json + archive/).
VectorRetriever is reserved for future embedding-based search with a pinned EMBEDDING_MODEL.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from src.shared.config import AppConfig
from src.shared.storage import StorageBackend

_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u4e00-\u9fff]+")


@dataclass(frozen=True)
class RetrievalResult:
    article: dict[str, Any]
    score: float
    digest_date: str


class BaseRetriever(ABC):
    """Unified retrieval contract separating the retrieval layer from the generation layer."""

    @abstractmethod
    def get_today(self, *, category: str = "") -> dict[str, Any]:
        """Return the latest daily digest, optionally filtered by category."""

    @abstractmethod
    def search(
        self,
        query: str = "",
        *,
        tag: str = "",
        category: str = "",
        date_from: str = "",
        date_to: str = "",
        top_k: int = 5,
    ) -> list[RetrievalResult]:
        """Search indexed digests and return up to top_k ranked results."""


class KeywordRetriever(BaseRetriever):
    """Zero-dependency keyword, tag, category, and date-range retriever over S3/local digests."""

    def __init__(self, storage: StorageBackend) -> None:
        self.storage = storage

    def get_today(self, *, category: str = "") -> dict[str, Any]:
        if not self.storage.exists("latest.json"):
            return {"date": "", "total_articles": 0, "categories": {}, "articles": []}

        digest = self.storage.read_json("latest.json")
        if not category:
            return digest

        cat_key = category.strip().lower()
        filtered = [
            a for a in (digest.get("articles") or []) if str(a.get("category", "")).lower() == cat_key
        ]
        return {
            **digest,
            "total_articles": len(filtered),
            "articles": filtered,
        }

    def _load_digests(self, date_from: str = "", date_to: str = "") -> list[dict[str, Any]]:
        digests: list[dict[str, Any]] = []
        if self.storage.exists("archive/index.json"):
            index = self.storage.read_json("archive/index.json")
            for entry in index.get("dates") or []:
                date_str = str(entry.get("date") or "")
                path = str(entry.get("path") or f"archive/{date_str}.json")
                if date_from and date_str < date_from:
                    continue
                if date_to and date_str > date_to:
                    continue
                if self.storage.exists(path):
                    digests.append(self.storage.read_json(path))
        elif self.storage.exists("latest.json"):
            digest = self.storage.read_json("latest.json")
            date_str = str(digest.get("date") or "")
            if (not date_from or date_str >= date_from) and (not date_to or date_str <= date_to):
                digests.append(digest)
        return digests

    def search(
        self,
        query: str = "",
        *,
        tag: str = "",
        category: str = "",
        date_from: str = "",
        date_to: str = "",
        top_k: int = 5,
    ) -> list[RetrievalResult]:
        if top_k <= 0:
            return []

        tokens = [t.lower() for t in _TOKEN_RE.findall(query)]
        tag_filter = tag.strip().lower()
        cat_filter = category.strip().lower()

        scored: list[RetrievalResult] = []
        for digest in self._load_digests(date_from=date_from, date_to=date_to):
            digest_date = str(digest.get("date") or "")
            for article in digest.get("articles") or []:
                if cat_filter and str(article.get("category", "")).lower() != cat_filter:
                    continue
                article_tags = [str(t).lower() for t in (article.get("tags") or [])]
                if tag_filter and not any(tag_filter in t for t in article_tags):
                    continue

                if not tokens:
                    scored.append(RetrievalResult(article=article, score=1.0, digest_date=digest_date))
                    continue

                score = _score_article(article, tokens)
                if score > 0:
                    scored.append(RetrievalResult(article=article, score=score, digest_date=digest_date))

        scored.sort(key=lambda r: (r.score, r.digest_date), reverse=True)
        return scored[:top_k]


def _score_article(article: dict[str, Any], tokens: list[str]) -> float:
    title = str(article.get("title") or "").lower()
    summary = str(article.get("summary") or "").lower()
    key_points = " ".join(str(p) for p in (article.get("key_points") or [])).lower()
    tags = " ".join(str(t) for t in (article.get("tags") or [])).lower()
    source = str(article.get("source") or "").lower()

    score = 0.0
    for token in tokens:
        if token in title:
            score += 4.0
        if token in tags:
            score += 3.0
        if token in key_points:
            score += 2.0
        if token in summary:
            score += 1.5
        if token in source:
            score += 1.0
    return score


class VectorRetriever(BaseRetriever):
    """Reserved interface for future embedding-based search.

    To keep index compatibility, EMBEDDING_MODEL must stay pinned once vectors are indexed.
    """

    def __init__(self, storage: StorageBackend, embedding_model: str) -> None:
        if not embedding_model.strip():
            raise ValueError("EMBEDDING_MODEL must be set and pinned before enabling VectorRetriever.")
        self.storage = storage
        self.embedding_model = embedding_model.strip()

    def get_today(self, *, category: str = "") -> dict[str, Any]:
        return KeywordRetriever(self.storage).get_today(category=category)

    def search(
        self,
        query: str = "",
        *,
        tag: str = "",
        category: str = "",
        date_from: str = "",
        date_to: str = "",
        top_k: int = 5,
    ) -> list[RetrievalResult]:
        raise NotImplementedError(
            f"VectorRetriever (embedding_model={self.embedding_model}) is reserved for a future iteration."
        )


def create_retriever(config: AppConfig, storage: StorageBackend) -> BaseRetriever:
    """Instantiate the configured retrieval backend."""
    backend = config.retriever_backend.strip().lower()
    if backend == "vector":
        return VectorRetriever(storage=storage, embedding_model=config.embedding_model)
    return KeywordRetriever(storage=storage)
