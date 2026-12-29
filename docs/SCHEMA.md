# Data Schemas & S3 Knowledge Base Layout

Version: `1.0`

This document defines the unified data contracts for the **Personal Daily News Intelligence Hub** (`Batch Job -> SQS/DLQ -> Worker -> S3 Knowledge Base -> RAG / MCP / Static UI`).

## 1. Dynamic Categories (`category`)

Categories are **100% config-driven** via `config/sources.yaml` (never hardcoded in Python or the frontend). The default configuration ships with:

| Key | Label | Scope |
| :--- | :--- | :--- |
| `ai` | AI 與前沿模型 | LLM 架構、Agent 工程、開源權重、RAG / LoRA、AI 安全與成本優化 |
| `engineering` | 軟體工程與後端復盤 | 系統設計、Java / Spring Boot、AWS / Serverless、資料庫與 Post-mortems |
| `global_news` | 國際與科技要聞 | BBC 官方國際／科技 RSS 與過濾後的英文 Google News RSS（排除 Yahoo 與港澳台內地中文媒體） |
| `hk_apac_tech` | 香港／亞太科技與職場動向 | AWS 香港區（`ap-east-1`）、創科政策、DATA.GOV.HK、客觀 IT 市場報告 |
| `hardware_oss` | 硬體與開源玩具 | 本地推論硬體、PC/桌面設備、ESP32 / E-Ink、selfhosted 專案 |
| `interest` | 足球數據與戰術分析 | 足球數據、戰術板與賽事深度解讀（每日限定 1–2 則） |

## 2. S3 Path Conventions (Mirrored in `local_data/`)

- `items/YYYY-MM-DD/<id>.json` — Single-article idempotent output & cache (written by Worker).
- `latest.json` — Latest daily digest (written by Aggregator; read by Frontend & MCP).
- `archive/YYYY-MM-DD.json` — Historical daily snapshot (written by Aggregator).
- `archive/index.json` — Date index with article counts & cost summary (lets static frontend list dates without `s3:ListBucket`).
- `dlq/YYYY-MM-DD.json` — Local dry-run simulated DLQ records only.

## 3. SQS Task Message (`Fetcher` -> `SQS` -> `Worker`)

```json
{
  "schema_version": "1.0",
  "id": "a1b2c3d4e5f67890",
  "dedup_key": "github:owner/repo",
  "url": "https://github.com/owner/repo",
  "title": "owner/repo",
  "source": "github_trending",
  "source_type": "github_trending",
  "source_category_hint": "ai",
  "source_summary": "Short description from HN / GitHub / RSS / API",
  "score": 420,
  "published_at": "2026-12-29T08:00:00Z",
  "fetched_at": "2026-12-29T09:00:00Z",
  "target_date": "2026-12-29"
}
```

- `source_type`: Identifies which pluggable adapter produced the item (`rss`, `hacker_news`, `github_trending`, `json_api`).
- `id`: First 16 hex characters of `SHA-256(dedup_key)`.
- `dedup_key`: `github:<owner>/<repo>` (lowercased) for GitHub repositories, or normalized URL (tracking params stripped, trailing slash removed) for web articles.

## 4. Single Article Summary (`items/YYYY-MM-DD/<id>.json`)

```json
{
  "schema_version": "1.0",
  "id": "a1b2c3d4e5f67890",
  "dedup_key": "https://example.com/article",
  "url": "https://example.com/article",
  "title": "Example AI Architecture Deep Dive",
  "source": "hacker_news",
  "category": "ai",
  "tags": ["LLM", "Agent", "Cost-Optimization"],
  "summary": "繁體中文精簡摘要（2–3 句，保留英文專有名詞）。",
  "key_points": [
    "重點一",
    "重點二"
  ],
  "content_fallback": false,
  "published_at": "2026-12-29T08:00:00Z",
  "fetched_at": "2026-12-29T09:00:00Z",
  "llm_usage": {
    "model": "deepseek-chat",
    "input_tokens": 1420,
    "output_tokens": 235,
    "latency_sec": 1.84,
    "estimated_cost_usd": 0.000245
  }
}
```

- `content_fallback`: `true` if full-page extraction failed (e.g., 403/paywall) and the Worker fell back to `title` + `source_summary`.

## 5. Daily Digest (`latest.json` & `archive/YYYY-MM-DD.json`)

```json
{
  "schema_version": "1.0",
  "date": "2026-12-29",
  "generated_at": "2026-12-29T09:05:12Z",
  "total_articles": 15,
  "categories": {
    "ai": "AI 與前沿模型",
    "engineering": "軟體工程與後端復盤",
    "global_news": "國際與科技要聞",
    "hk_apac_tech": "香港／亞太科技與職場動向",
    "hardware_oss": "硬體與開源玩具",
    "interest": "足球數據與戰術分析（大腦換氣區）"
  },
  "category_counts": {
    "ai": 6,
    "engineering": 4,
    "global_news": 2,
    "hk_apac_tech": 1,
    "hardware_oss": 1,
    "interest": 1
  },
  "total_usage": {
    "input_tokens": 21300,
    "output_tokens": 3525,
    "total_latency_sec": 26.8,
    "estimated_cost_usd": 0.003675
  },
  "articles": []
}
```

- `categories`: Embedded snapshot of active `{key: label}` from `config/sources.yaml` so static UIs and MCP clients render labels without fetching YAML.

## 6. Archive Index (`archive/index.json`)

```json
{
  "schema_version": "1.0",
  "updated_at": "2026-12-29T09:05:12Z",
  "dates": [
    {
      "date": "2026-12-29",
      "total_articles": 15,
      "category_counts": {
        "ai": 8,
        "engineering": 4,
        "hk_apac_tech": 1,
        "hardware_oss": 1,
        "interest": 1
      },
      "estimated_cost_usd": 0.003675,
      "path": "archive/2026-12-29.json"
    }
  ]
}
```
