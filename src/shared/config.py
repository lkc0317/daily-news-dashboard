"""Configuration loader for environment variables and dynamic sources.yaml."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_LLM_BASE_URL = "https://api.deepseek.com"
DEFAULT_LLM_MODEL = "deepseek-chat"
DEFAULT_AWS_REGION = "ap-east-1"


def load_dotenv_file(dotenv_path: Path | str = ".env") -> None:
    """Load simple KEY=VALUE lines from .env into os.environ without overriding existing vars.

    Never logs values so secrets cannot leak.
    """
    path = Path(dotenv_path)
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class CategoryDef:
    key: str
    label: str
    description: str
    max_per_day: int = 5


@dataclass(frozen=True)
class FilterConfig:
    exclude_domains: tuple[str, ...] = ()
    exclude_source_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class SourcesConfig:
    max_articles_per_run: int = 20
    lookback_hours: int = 36
    default_category: str = "ai"
    filters: FilterConfig = field(default_factory=FilterConfig)
    categories: dict[str, CategoryDef] = field(default_factory=dict)
    sources: dict[str, Any] = field(default_factory=dict)

    @property
    def category_labels(self) -> dict[str, str]:
        return {k: v.label for k, v in self.categories.items()}

    def resolve_category(self, candidate: str | None) -> str:
        """Return a valid category key, falling back to default_category or first defined key."""
        if candidate and candidate in self.categories:
            return candidate
        if self.default_category in self.categories:
            return self.default_category
        if self.categories:
            return next(iter(self.categories.keys()))
        return candidate or "general"


@dataclass(frozen=True)
class AppConfig:
    llm_base_url: str = DEFAULT_LLM_BASE_URL
    llm_api_key: str = ""
    llm_model: str = DEFAULT_LLM_MODEL
    llm_timeout_sec: int = 30
    llm_max_output_tokens: int = 500
    retriever_backend: str = "keyword"
    embedding_model: str = ""
    sources_config_path: str = "config/sources.yaml"
    private_rss_feeds: tuple[str, ...] = ()
    max_articles_per_run: int = 20
    max_article_chars: int = 8000
    storage_mode: str = "local"
    local_data_dir: str = "./local_data"
    s3_bucket_name: str = ""
    sqs_queue_url: str = ""
    aws_region: str = DEFAULT_AWS_REGION

    @classmethod
    def from_env(cls, load_dotenv: bool = True) -> "AppConfig":
        if load_dotenv:
            load_dotenv_file()

        private_raw = os.environ.get("PRIVATE_RSS_FEEDS", "").strip()
        private_feeds = tuple(
            url.strip() for url in private_raw.split(",") if url.strip()
        )
        return cls(
            llm_base_url=os.environ.get("LLM_BASE_URL", DEFAULT_LLM_BASE_URL).strip(),
            llm_api_key=os.environ.get("LLM_API_KEY", "").strip(),
            llm_model=os.environ.get("LLM_MODEL", DEFAULT_LLM_MODEL).strip(),
            llm_timeout_sec=_parse_int(os.environ.get("LLM_TIMEOUT_SEC"), 30),
            llm_max_output_tokens=_parse_int(os.environ.get("LLM_MAX_OUTPUT_TOKENS"), 500),
            retriever_backend=os.environ.get("RETRIEVER_BACKEND", "keyword").strip(),
            embedding_model=os.environ.get("EMBEDDING_MODEL", "").strip(),
            sources_config_path=os.environ.get("SOURCES_CONFIG_PATH", "config/sources.yaml").strip(),
            private_rss_feeds=private_feeds,
            max_articles_per_run=_parse_int(os.environ.get("MAX_ARTICLES_PER_RUN"), 20),
            max_article_chars=_parse_int(os.environ.get("MAX_ARTICLE_CHARS"), 8000),
            storage_mode=os.environ.get("STORAGE_MODE", "local").strip().lower(),
            local_data_dir=os.environ.get("LOCAL_DATA_DIR", "./local_data").strip(),
            s3_bucket_name=os.environ.get("S3_BUCKET_NAME", "").strip(),
            sqs_queue_url=os.environ.get("SQS_QUEUE_URL", "").strip(),
            aws_region=os.environ.get("AWS_REGION", DEFAULT_AWS_REGION).strip(),
        )


def _parse_int(raw: str | None, default: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def load_sources_config(path: Path | str = "config/sources.yaml") -> SourcesConfig:
    """Parse dynamic categories, global filters, and source definitions from YAML."""
    config_path = Path(path)
    if not config_path.is_file():
        raise FileNotFoundError(f"Sources config not found: {config_path}")

    raw: dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    defaults = raw.get("defaults") or {}
    raw_filters = raw.get("filters") or {}
    raw_categories = raw.get("categories") or {}
    sources = raw.get("sources") or {}

    filters = FilterConfig(
        exclude_domains=tuple(
            str(d).strip().lower() for d in (raw_filters.get("exclude_domains") or []) if str(d).strip()
        ),
        exclude_source_names=tuple(
            str(s).strip().lower() for s in (raw_filters.get("exclude_source_names") or []) if str(s).strip()
        ),
    )

    categories: dict[str, CategoryDef] = {}
    for key, spec in raw_categories.items():
        if not isinstance(spec, dict):
            continue
        cat_key = str(key).strip()
        categories[cat_key] = CategoryDef(
            key=cat_key,
            label=str(spec.get("label") or cat_key),
            description=str(spec.get("description") or ""),
            max_per_day=int(spec.get("max_per_day", 5)),
        )

    return SourcesConfig(
        max_articles_per_run=int(defaults.get("max_articles_per_run", 20)),
        lookback_hours=int(defaults.get("lookback_hours", 36)),
        default_category=str(defaults.get("default_category", "ai")),
        filters=filters,
        categories=categories,
        sources=sources,
    )
