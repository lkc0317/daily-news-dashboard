"""Worker processor (idempotent per-article cache) & AWS Lambda SQS entrypoint."""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from src.fetcher.adapters.base import http_get_text
from src.shared.config import AppConfig, SourcesConfig, load_sources_config
from src.shared.llm_client import BaseLLMClient, create_llm_client
from src.shared.schemas import ArticleSummary, TaskMessage
from src.shared.storage import StorageBackend, create_storage
from src.worker.extractor import extract_task_content
from src.worker.summarizer import summarize_task

logger = logging.getLogger(__name__)


def item_storage_key(target_date: str, article_id: str) -> str:
    return f"items/{target_date}/{article_id}.json"


def process_task(
    task: TaskMessage,
    *,
    storage: StorageBackend,
    llm_client: BaseLLMClient,
    sources_cfg: SourcesConfig,
    max_article_chars: int = 8000,
    max_output_tokens: int = 500,
    getter: Callable[[str, int], str] = http_get_text,
    skip_if_cached: bool = True,
) -> tuple[ArticleSummary, bool]:
    """Process one TaskMessage idempotently.

    Returns (ArticleSummary, cache_hit).
    """
    key = item_storage_key(task.target_date, task.id)
    if skip_if_cached and storage.exists(key):
        logger.info("cache_hit id=%s key=%s", task.id, key)
        return ArticleSummary.from_dict(storage.read_json(key)), True

    extracted = extract_task_content(task, max_chars=max_article_chars, getter=getter)
    summary = summarize_task(
        task,
        extracted,
        llm_client=llm_client,
        sources_cfg=sources_cfg,
        max_output_tokens=max_output_tokens,
    )
    storage.write_json(key, summary.to_dict())
    return summary, False


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:  # noqa: ARG001
    """AWS Lambda entrypoint consuming SQS Records.

    Raises on failure so SQS retries up to maxReceiveCount and then routes to DLQ.
    """
    config = AppConfig.from_env(load_dotenv=False)
    sources_cfg = load_sources_config(config.sources_config_path)
    storage = create_storage(config)
    llm_client = create_llm_client(config, mock=False)

    processed = 0
    cached = 0
    for record in event.get("Records") or []:
        body = json.loads(record["body"])
        task = TaskMessage.from_dict(body)
        _, hit = process_task(
            task,
            storage=storage,
            llm_client=llm_client,
            sources_cfg=sources_cfg,
            max_article_chars=config.max_article_chars,
            max_output_tokens=config.llm_max_output_tokens,
        )
        processed += 1
        if hit:
            cached += 1

    return {"statusCode": 200, "processed": processed, "cached": cached}
