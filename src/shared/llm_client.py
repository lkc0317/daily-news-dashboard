"""Vendor-agnostic LLM client with token, latency, and USD cost observability."""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

from src.shared.config import AppConfig
from src.shared.pricing import estimate_cost_usd
from src.shared.schemas import LLMUsage

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMResponse:
    content: str
    usage: LLMUsage


class BaseLLMClient(ABC):
    @abstractmethod
    def chat(self, system_prompt: str, user_prompt: str, max_output_tokens: int = 500) -> LLMResponse:
        """Send a single chat completion request and return text + usage metrics."""


class MockLLMClient(BaseLLMClient):
    """Deterministic zero-cost client for offline tests and dry-run pipeline verification."""

    def __init__(self, model: str = "mock-llm") -> None:
        self.model = model

    def chat(self, system_prompt: str, user_prompt: str, max_output_tokens: int = 500) -> LLMResponse:
        started = time.perf_counter()
        title = _extract_field(user_prompt, "TITLE:") or "Untitled Article"
        source = _extract_field(user_prompt, "SOURCE:") or "unknown"
        hint = _extract_field(user_prompt, "CATEGORY_HINT:") or "ai"
        fallback_raw = _extract_field(user_prompt, "CONTENT_FALLBACK:") or "false"
        is_fallback = fallback_raw.lower() == "true"

        tags = [source.replace("_", "-").title() if source else "Tech"]
        lower_title = title.lower()
        for kw, tag in [
            ("ai", "AI"),
            ("llm", "LLM"),
            ("agent", "Agent"),
            ("aws", "AWS"),
            ("cloudflare", "Post-mortem"),
            ("football", "Football"),
            ("esp32", "ESP32"),
            ("github", "Open-Source"),
        ]:
            if kw in lower_title and tag not in tags:
                tags.append(tag)
        tags = tags[:4]

        mode_note = "（僅依標題與來源簡介產生）" if is_fallback else "（已解析內文產生）"
        payload = {
            "category": hint,
            "tags": tags,
            "summary": f"[Mock 摘要] 《{title}》來自 {source}{mode_note}，適合納入每日情報追蹤與後續 RAG 檢索。",
            "key_points": [
                f"來源分類建議：{hint}",
                "本條目由本機離線 Mock LLM 產生，零 API 成本。",
            ],
        }
        content = json.dumps(payload, ensure_ascii=False)
        input_tokens = max(1, (len(system_prompt) + len(user_prompt)) // 4)
        output_tokens = max(1, len(content) // 4)
        latency = round(time.perf_counter() - started, 4)
        usage = LLMUsage(
            model=self.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_sec=latency,
            estimated_cost_usd=estimate_cost_usd(self.model, input_tokens, output_tokens),
        )
        return LLMResponse(content=content, usage=usage)


class OpenAICompatibleClient(BaseLLMClient):
    """OpenAI-compatible client reading LLM_BASE_URL / LLM_API_KEY / LLM_MODEL.

    Uses max_retries=0 so retries are controlled solely by SQS / caller guardrails.
    Never logs LLM_API_KEY.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_sec: int = 30,
    ) -> None:
        if not api_key or api_key == "sk-replace-me":
            raise ValueError("LLM_API_KEY is missing or still set to placeholder value.")
        from openai import OpenAI  # lazy import so tests/dry-run don't require SDK at import time

        self.model = model
        self._client = OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout_sec,
            max_retries=0,
        )

    def chat(self, system_prompt: str, user_prompt: str, max_output_tokens: int = 500) -> LLMResponse:
        started = time.perf_counter()
        response = self._client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=max_output_tokens,
            temperature=0.2,
        )
        latency = round(time.perf_counter() - started, 4)
        content = (response.choices[0].message.content or "").strip()
        raw_usage = response.usage
        input_tokens = int(getattr(raw_usage, "prompt_tokens", 0) or 0)
        output_tokens = int(getattr(raw_usage, "completion_tokens", 0) or 0)
        cost = estimate_cost_usd(self.model, input_tokens, output_tokens)

        logger.info(
            "llm_call model=%s input_tokens=%d output_tokens=%d latency_sec=%.3f cost_usd=%.6f",
            self.model,
            input_tokens,
            output_tokens,
            latency,
            cost,
        )
        return LLMResponse(
            content=content,
            usage=LLMUsage(
                model=self.model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_sec=latency,
                estimated_cost_usd=cost,
            ),
        )


def create_llm_client(config: AppConfig, mock: bool = False) -> BaseLLMClient:
    if mock:
        return MockLLMClient()
    return OpenAICompatibleClient(
        base_url=config.llm_base_url,
        api_key=config.llm_api_key,
        model=config.llm_model,
        timeout_sec=config.llm_timeout_sec,
    )


def _extract_field(text: str, prefix: str) -> str:
    for line in text.splitlines():
        if line.startswith(prefix):
            return line[len(prefix) :].strip()
    return ""
