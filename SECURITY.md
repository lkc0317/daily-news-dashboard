# Security & Privacy Policy

## Public Repository Hygiene
This repository is intended to be public on GitHub. Contributors and agents MUST NOT commit:
1. API keys, tokens, credentials, `.env` files, or private keys (`*.pem`, `*.key`).
2. Personal local filesystem paths, personal email addresses, AWS Account IDs, or private S3 bucket names.
3. Live scraped datasets containing private or unreviewed data (`local_data/` is gitignored).

## Runtime Guardrails
- **Secret redaction**: Never print `LLM_API_KEY` or `Authorization` headers in logs or exception traces.
- **Cost protection**: Cap daily article volume, article character length, LLM output tokens, SQS retries (`maxReceiveCount`), and Lambda Reserved Concurrency.
- **Prompt-injection resilience**: Treat scraped web article text as untrusted data; keep system instructions strictly separated from article content.

## Reporting Issues
If you discover a leaked secret or security issue, please report it privately to the repository owner before opening a public issue.
