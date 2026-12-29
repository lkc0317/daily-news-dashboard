"""URL normalization, GitHub owner/repo deduplication, and deterministic ID generation."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from src.shared.schemas import TaskMessage

_TRACKING_PARAM_PREFIXES = ("utm_",)
_TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "source"}
_GITHUB_REPO_RE = re.compile(r"^/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
_GITHUB_RESERVED = {
    "trending",
    "topics",
    "explore",
    "settings",
    "organizations",
    "orgs",
    "features",
    "pricing",
    "enterprise",
    "marketplace",
    "search",
    "about",
    "notifications",
}


def normalize_url(raw_url: str) -> str:
    """Normalize a URL by removing tracking query params, fragments, and trailing slashes."""
    url = raw_url.strip()
    if not url:
        return ""
    parsed = urlparse(url)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]

    path = parsed.path.rstrip("/")
    query_items = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith(_TRACKING_PARAM_PREFIXES) and k.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(sorted(query_items))
    return urlunparse((scheme, netloc, path, "", query, ""))


def make_dedup_key(url: str) -> str:
    """Return `github:owner/repo` for GitHub repository URLs, else normalized URL."""
    normalized = normalize_url(url)
    parsed = urlparse(normalized)
    if parsed.netloc in {"github.com", "mobile.github.com"}:
        match = _GITHUB_REPO_RE.match(parsed.path)
        if match:
            owner, repo = match.group(1).lower(), match.group(2).lower()
            if owner not in _GITHUB_RESERVED:
                return f"github:{owner}/{repo}"
    return normalized


def make_article_id(dedup_key: str) -> str:
    """Generate a deterministic 16-hex-char ID from a dedup key."""
    return hashlib.sha256(dedup_key.encode("utf-8")).hexdigest()[:16]


def deduplicate_tasks(tasks: list[TaskMessage]) -> list[TaskMessage]:
    """Deduplicate TaskMessages preserving first-seen order (or higher score if preferred)."""
    seen: set[str] = set()
    unique: list[TaskMessage] = []
    for task in tasks:
        if not task.dedup_key or task.dedup_key in seen:
            continue
        seen.add(task.dedup_key)
        unique.append(task)
    return unique
