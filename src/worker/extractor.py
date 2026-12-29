"""Article & GitHub README extractor with 403/paywall fallback and length cap."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Callable

from src.fetcher.adapters.base import http_get_text
from src.shared.schemas import TaskMessage

logger = logging.getLogger(__name__)

_MIN_USEFUL_CHARS = 120
_GITHUB_KEY_RE = re.compile(r"^github:([^/]+)/([^/]+)$")


@dataclass(frozen=True)
class ExtractedContent:
    text: str
    content_fallback: bool


def extract_readable_text(html_text: str) -> str:
    """Strip scripts/styles/navigation and extract readable body text."""
    from bs4 import BeautifulSoup  # lazy import

    soup = BeautifulSoup(html_text, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "noscript", "svg"]):
        tag.decompose()

    container = soup.find("article") or soup.find("main") or soup.body or soup
    text = container.get_text("\n", strip=True)
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _fetch_github_readme(owner: str, repo: str, getter: Callable[[str, int], str], timeout_sec: int) -> str:
    candidates = [
        f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/README.md",
        f"https://raw.githubusercontent.com/{owner}/{repo}/main/README.md",
        f"https://raw.githubusercontent.com/{owner}/{repo}/master/README.md",
    ]
    for url in candidates:
        try:
            text = getter(url, timeout_sec)
            if text and len(text.strip()) >= _MIN_USEFUL_CHARS:
                return text.strip()
        except Exception:  # noqa: BLE001
            continue
    return ""


def extract_task_content(
    task: TaskMessage,
    *,
    max_chars: int = 8000,
    timeout_sec: int = 12,
    getter: Callable[[str, int], str] = http_get_text,
) -> ExtractedContent:
    """Extract GitHub README or webpage text; fall back to title + source_summary on failure."""
    text = ""
    try:
        gh_match = _GITHUB_KEY_RE.match(task.dedup_key)
        if gh_match:
            owner, repo = gh_match.group(1), gh_match.group(2)
            text = _fetch_github_readme(owner, repo, getter, timeout_sec)
        else:
            raw_html = getter(task.url, timeout_sec)
            text = extract_readable_text(raw_html)
    except Exception as exc:  # noqa: BLE001 — expected on 403/paywall/bot-blocked sites
        logger.info("extract_fallback id=%s url=%s reason=%s", task.id, task.url, type(exc).__name__)
        text = ""

    if len(text.strip()) < _MIN_USEFUL_CHARS:
        fallback = "\n".join(part for part in [task.title, task.source_summary] if part.strip())
        return ExtractedContent(text=fallback[:max_chars], content_fallback=True)

    return ExtractedContent(text=text[:max_chars], content_fallback=False)
