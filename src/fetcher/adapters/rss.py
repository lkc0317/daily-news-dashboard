"""RSS / Atom / Reddit / Google News RSS adapter with triple-layer source & CJK filters."""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

from src.fetcher.adapters.base import BaseSourceAdapter, http_get_text, utc_now_iso
from src.fetcher.dedup import make_article_id, make_dedup_key
from src.shared.config import FilterConfig
from src.shared.schemas import TaskMessage

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
_TAG_RE = re.compile(r"<[^>]+>")


def contains_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text))


def strip_html(text: str) -> str:
    cleaned = _TAG_RE.sub(" ", text or "")
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _domain_matches(url_or_domain: str, blocked_domains: tuple[str, ...]) -> bool:
    if not url_or_domain or not blocked_domains:
        return False
    parsed = urlparse(url_or_domain if "://" in url_or_domain else f"https://{url_or_domain}")
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return any(host == d or host.endswith(f".{d}") for d in blocked_domains)


def _source_name_blocked(source_name: str, blocked_names: tuple[str, ...]) -> bool:
    if not source_name or not blocked_names:
        return False
    lower = source_name.lower()
    return any(token in lower for token in blocked_names)


def parse_feed_xml(
    xml_text: str,
    *,
    source_name: str,
    category_hint: str,
    target_date: str,
    max_items: int = 3,
    include_keywords: tuple[str, ...] = (),
    exclude_cjk: bool = False,
    global_filters: FilterConfig | None = None,
) -> list[TaskMessage]:
    """Parse RSS 2.0 or Atom XML into normalized TaskMessage items with filtering."""
    root = ET.fromstring(xml_text)
    now_iso = utc_now_iso()
    items = root.findall(".//item")
    is_atom = False
    if not items:
        items = root.findall(".//{http://www.w3.org/2005/Atom}entry") or root.findall(".//entry")
        is_atom = True

    results: list[TaskMessage] = []
    inc_kw = tuple(k.lower() for k in include_keywords if k.strip())

    for entry in items:
        if len(results) >= max_items:
            break

        if is_atom:
            title = _atom_text(entry, "title")
            link = _atom_link(entry)
            summary = strip_html(_atom_text(entry, "summary") or _atom_text(entry, "content"))
            published = _atom_text(entry, "published") or _atom_text(entry, "updated") or now_iso
            entry_source_name = ""
            entry_source_url = ""
        else:
            title = (entry.findtext("title") or "").strip()
            link = (entry.findtext("link") or "").strip()
            summary = strip_html(entry.findtext("description") or "")
            published = (entry.findtext("pubDate") or "").strip() or now_iso
            src_el = entry.find("source")
            entry_source_name = (src_el.text or "").strip() if src_el is not None else ""
            entry_source_url = (src_el.attrib.get("url") or "").strip() if src_el is not None else ""

        if not title or not link:
            continue

        # Google News RSS often appends " - Source Name" to the title
        if not entry_source_name and " - " in title and "news.google.com" in link:
            entry_source_name = title.rsplit(" - ", 1)[-1].strip()

        # Layer 1: Optional include_keywords (e.g. ap-east-1 / Hong Kong for AWS What's New)
        if inc_kw:
            haystack = f"{title} {summary}".lower()
            if not any(kw in haystack for kw in inc_kw):
                continue

        # Layer 2: Global domain & source-name exclusion (Yahoo & HK/MO/TW/CN outlets)
        if global_filters is not None:
            if (
                _domain_matches(link, global_filters.exclude_domains)
                or _domain_matches(entry_source_url, global_filters.exclude_domains)
                or _source_name_blocked(entry_source_name, global_filters.exclude_source_names)
            ):
                continue

        # Layer 3: Optional CJK exclusion (catches Chinese outlets on unknown domains)
        if exclude_cjk and (contains_cjk(title) or contains_cjk(entry_source_name)):
            continue

        dedup_key = make_dedup_key(link)
        article_id = make_article_id(dedup_key)
        display_source = f"{source_name} ({entry_source_name})" if entry_source_name else source_name
        results.append(
            TaskMessage(
                id=article_id,
                dedup_key=dedup_key,
                url=link,
                title=strip_html(title),
                source=display_source,
                source_type="rss",
                source_category_hint=category_hint,
                source_summary=summary[:500],
                score=0,
                published_at=published,
                fetched_at=now_iso,
                target_date=target_date,
            )
        )
    return results


def _atom_text(entry: ET.Element, tag: str) -> str:
    el = entry.find(f"{{http://www.w3.org/2005/Atom}}{tag}")
    if el is None:
        el = entry.find(tag)
    return (el.text or "").strip() if el is not None else ""


def _atom_link(entry: ET.Element) -> str:
    links = entry.findall("{http://www.w3.org/2005/Atom}link") or entry.findall("link")
    for el in links:
        rel = el.attrib.get("rel", "alternate")
        href = el.attrib.get("href", "").strip()
        if rel == "alternate" and href:
            return href
    for el in links:
        href = el.attrib.get("href", "").strip()
        if href:
            return href
    return ""


class RSSFeedAdapter(BaseSourceAdapter):
    """Fetches a single RSS / Atom / Google News RSS / Reddit .rss feed."""

    source_type = "rss"

    def __init__(
        self,
        *,
        name: str,
        url: str,
        category_hint: str,
        max_items: int = 2,
        include_keywords: tuple[str, ...] = (),
        exclude_cjk: bool = False,
        apply_global_filters: bool = False,
        global_filters: FilterConfig | None = None,
        timeout_sec: int = 15,
    ) -> None:
        self.name = name
        self.url = url
        self.category_hint = category_hint
        self.max_items = max_items
        self.include_keywords = include_keywords
        self.exclude_cjk = exclude_cjk
        self.apply_global_filters = apply_global_filters
        self.global_filters = global_filters
        self.timeout_sec = timeout_sec

    def fetch(self, target_date: str) -> list[TaskMessage]:
        xml_text = http_get_text(self.url, timeout_sec=self.timeout_sec)
        return parse_feed_xml(
            xml_text,
            source_name=self.name,
            category_hint=self.category_hint,
            target_date=target_date,
            max_items=self.max_items,
            include_keywords=self.include_keywords,
            exclude_cjk=self.exclude_cjk,
            global_filters=self.global_filters if self.apply_global_filters else None,
        )
