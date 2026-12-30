# Changelog

## Unreleased

- Use `gitignore` pattern factory in `pathspec` to remove deprecation warnings.
- Expand sensitive file exclusions (`*.p8`, `auth.json`, `*.tfstate`, `*.tfvars`).
- Add `default_format` to `ContextForgeConfig` and `GENERATED_AT` header in plain text exports.
- Add `contextforge eval` CLI command and `GET /api/config` REST endpoint.
- Add dashboard Copy-to-Clipboard button and button hover/disabled transitions.
- Configure `asyncio_default_fixture_loop_scope = "function"` in `pyproject.toml`.

## 0.1.0 — 2026-12-30

- Initial open-source release of **ContextForge**.
- Repository scanner with `.gitignore`, language detection, and secret exclusions.
- Code intelligence parser (Tree-sitter + Python AST and TS/JS fallbacks).
- NetworkX dependency and symbol knowledge graph.
- SQLite + FTS5 incremental indexing and Hybrid RAG retriever.
- Token-budget context optimizer and Markdown/JSON/text exporters.
- Evaluation metrics (`token_utilization`, `redundancy_ratio`, `avg_relevance`, `latency_ms`, `precision_at_k`, `recall_at_k`).
- Typer CLI, FastAPI REST API, MCP server, and React + TypeScript dashboard.
- OpenAI, Anthropic, Gemini, and Ollama adapters with explicit consent enforcement.
- Dockerfile, docker-compose.yml, pytest test suite, and documentation.
