# Project Playbook — Personal News Intelligence Hub

> Keep this file under 60 lines: directory map, stage gates, and hard rules only.

## 1. Directory Map
- `config/`      : `sources.yaml` & `sources.example.yaml` (pluggable sources, filters, dynamic categories)
- `docs/`        : `SCHEMA.md` (unified JSON schemas, dynamic categories, S3 knowledge base layout)
- `src/shared/`  : Config, schemas, vendor-agnostic LLM client, pricing, storage, retriever
- `src/fetcher/` : Batch job + pluggable source adapters (RSS/HN/GitHub/API), dedup, SQS dispatch
- `src/worker/`  : Content extraction, fallback, LLM summary/classification, digest aggregation
- `src/mcp/`     : FastMCP server (`get_today_news`, `search_news`)
- `scripts/`     : Local dry-run (`run_local.py`) & RAG query test (`query_rag.py`)
- `web/`         : Minimal mobile-first static daily digest viewer
- `infra/`       : AWS SAM `template.yaml` & deployment config example
- `tests/`       : Deterministic offline unit tests (zero live API calls)

## 2. Stage Gates
1. **Phase 0 (Design)** -> Lock directory layout, sources/categories, JSON schemas, env vars.
2. **Phase 1 (MVP)** -> Fetcher + Worker + `run_local.py` (mock/live + retry/DLQ) + tests.
3. **Phase 2 (RAG + MCP)** -> Keyword/tag/category/date retriever + FastMCP server + query test.
4. **Phase 3 (Frontend)** -> Mobile-first static viewer reading `latest.json` & `archive/`.
5. **Phase 4 (AWS IaC)** -> `infra/template.yaml` (`sam validate`) + deployment `README.md`.

## 3. Hard Rules (Public Repo & Cost Safety)
1. **Never leak secrets or privacy**: Never commit `.env`, API keys, personal local paths, AWS Account IDs, or private bucket names. Never log `LLM_API_KEY`.
2. **Never inspect `.env`**: Agents must never read, print, or grep `.env` or `*.pem`/`*.key`.
3. **Cost & concurrency guardrails**: Always log `input_tokens`, `output_tokens`, `latency_sec`, and `estimated_cost_usd`. Enforce per-source/daily caps, `MAX_ARTICLE_CHARS`, `LLM_MAX_OUTPUT_TOKENS`, SQS DLQ, and Lambda Reserved Concurrency.
4. **Retrieval vs. Generation separation**: Keep `retriever` decoupled from answering LLM; if embeddings are added later, pin `EMBEDDING_MODEL`.
5. **Real verification**: Always run deterministic tests and report exact output; require explicit user confirmation before `git push` or `sam deploy`.
