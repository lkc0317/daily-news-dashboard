# Serverless Personal News Intelligence Hub

A self-hosted, config-driven daily news intelligence pipeline built on **AWS Serverless (EventBridge + SQS/DLQ + Lambda + S3)**, **Lightweight RAG**, **FastMCP**, and a **minimal static frontend**.

Fork the repo, edit `config/sources.yaml` with your own sources and categories, and deploy a near-zero-idle-cost personal news & knowledge base.

## Core Architecture

```mermaid
flowchart LR
    EB["EventBridge (Daily Batch)"] --> Fetcher["Lambda: Fetcher<br/>Pluggable Source Adapters + Dedup + Filters"]
    Fetcher --> SQS["AWS SQS (Task Queue)"]
    SQS -->|"MaxReceiveCount=2"| DLQ["AWS SQS DLQ"]
    SQS -->|"Reserved Concurrency"| Worker["Lambda: Worker<br/>Extract + LLM Summary + Classify"]
    Worker -->|"Idempotent Cache"| S3Items["S3: items/YYYY-MM-DD/{id}.json"]
    S3Items --> Agg["Aggregator"]
    Agg --> S3Out["S3 Knowledge Base<br/>latest.json + archive/"]
    S3Out --> Web["Static Mobile-First UI"]
    S3Out --> Ret["Retriever Layer (RAG)"]
    Ret --> MCP["FastMCP Server"]
    Ret --> Gen["Vendor-Agnostic LLM"]
```

## Key Design Principles
- **Multi-source & Pluggable**: RSS/Atom, Google News RSS (with source/domain/CJK filters), Hacker News, GitHub Trending, and reserved JSON API adapters all normalize into one unified task schema.
- **Dynamic Categories**: Categories, labels, and daily quotas live in `config/sources.yaml` — zero code changes to add or remove topics.
- **Cost & Reliability Guardrails**: Logs `input_tokens`, `output_tokens`, `latency_sec`, and `estimated_cost_usd` on every LLM call; enforces per-source caps, `MAX_ARTICLES_PER_RUN`, `MAX_ARTICLE_CHARS`, SQS DLQ, and Lambda Reserved Concurrency.
- **Retrieval vs. Generation Separation**: Answering LLM is vendor-agnostic (OpenAI-compatible SDK, default DeepSeek); retrieval layer is decoupled and ready for a pinned `EMBEDDING_MODEL` in the future.

## Roadmap
- [x] **Phase 0**: Architecture, dynamic config (`config/sources.yaml`), unified JSON schemas (`docs/SCHEMA.md`), public-repo security hygiene.
- [x] **Phase 1**: MVP pipeline (`Fetcher` + `Worker` + `Aggregator`) + `scripts/run_local.py` (local SQS/retry/DLQ dry-run) + unit tests.
- [x] **Phase 2**: Lightweight RAG Retriever + FastMCP Server (`get_today_news`, `search_news`) + RAG query test.
- [x] **Phase 3**: Mobile-first static frontend reading `latest.json` & `archive/` (with `localStorage` preferences).
- [ ] **Phase 4**: AWS SAM `infra/template.yaml` + deployment guide.

## Privacy & Security
See [SECURITY.md](./SECURITY.md). Never commit `.env`, API keys, or private/paid RSS feeds (use `PRIVATE_RSS_FEEDS` in your local `.env`).
