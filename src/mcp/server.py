"""Minimal FastMCP server exposing Personal News Intelligence Hub tools.

Install the optional MCP SDK before launching:
  pip install mcp
Run locally:
  python -m src.mcp.server
"""

from __future__ import annotations

from typing import Any

from src.shared.config import AppConfig
from src.shared.retriever import BaseRetriever, create_retriever
from src.shared.storage import create_storage


def _build_default_retriever() -> BaseRetriever:
    config = AppConfig.from_env(load_dotenv=True)
    storage = create_storage(config)
    return create_retriever(config, storage)


def get_today_news(category: str = "", retriever: BaseRetriever | None = None) -> dict[str, Any]:
    """Return today's summarized news digest, optionally filtered by category key."""
    active_retriever = retriever or _build_default_retriever()
    return active_retriever.get_today(category=category)


def search_news(
    query: str = "",
    tag: str = "",
    category: str = "",
    date_from: str = "",
    date_to: str = "",
    top_k: int = 5,
    retriever: BaseRetriever | None = None,
) -> list[dict[str, Any]]:
    """Search daily news archives by keyword, tag, category, and date range."""
    active_retriever = retriever or _build_default_retriever()
    try:
        parsed_k = int(top_k)
    except (TypeError, ValueError):
        parsed_k = 5
    clamped_k = max(1, min(parsed_k, 20))
    results = active_retriever.search(
        query=query,
        tag=tag,
        category=category,
        date_from=date_from,
        date_to=date_to,
        top_k=clamped_k,
    )
    return [
        {
            "date": r.digest_date,
            "score": r.score,
            "id": r.article.get("id", ""),
            "title": r.article.get("title", ""),
            "category": r.article.get("category", ""),
            "tags": r.article.get("tags", []),
            "source": r.article.get("source", ""),
            "url": r.article.get("url", ""),
            "summary": r.article.get("summary", ""),
            "key_points": r.article.get("key_points", []),
        }
        for r in results
    ]


def create_mcp_server():
    """Instantiate the FastMCP server (lazy-imports mcp SDK)."""
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "The 'mcp' package is not installed. Run `pip install mcp` to launch the MCP server."
        ) from exc

    mcp = FastMCP("daily-news-intelligence-hub")

    @mcp.tool(name="get_today_news")
    def tool_get_today_news(category: str = "") -> dict[str, Any]:
        """Get today's curated news digest (optional category filter)."""
        return get_today_news(category=category)

    @mcp.tool(name="search_news")
    def tool_search_news(
        query: str = "",
        tag: str = "",
        category: str = "",
        date_from: str = "",
        date_to: str = "",
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """Search archived news digests by keyword, tag, category, and date range."""
        return search_news(
            query=query,
            tag=tag,
            category=category,
            date_from=date_from,
            date_to=date_to,
            top_k=top_k,
        )

    return mcp


def main() -> None:
    server = create_mcp_server()
    server.run()


if __name__ == "__main__":
    main()
