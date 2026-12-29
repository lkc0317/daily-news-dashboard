"""Reserved JSON API adapter interface (e.g. DATA.GOV.HK open data catalog updates)."""

from __future__ import annotations

from src.fetcher.adapters.base import BaseSourceAdapter
from src.shared.schemas import TaskMessage


class JsonApiAdapter(BaseSourceAdapter):
    """Placeholder adapter for future REST JSON sources."""

    source_type = "json_api"

    def __init__(self, name: str, url: str, category_hint: str = "hk_apac_tech") -> None:
        self.name = name
        self.url = url
        self.category_hint = category_hint

    def fetch(self, target_date: str) -> list[TaskMessage]:
        raise NotImplementedError(
            f"JsonApiAdapter ({self.name}) is reserved for future extension."
        )
