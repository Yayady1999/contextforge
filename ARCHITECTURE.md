# Architecture

ContextForge is organized into decoupled Python modules under `src/contextforge/`:

1. **`scanner.py`** — Walks the repository respecting `.gitignore` (`pathspec`), excludes sensitive/generated files and binary blobs, computes SHA-256 hashes and token estimates.
2. **`parser.py`** — Extracts symbols (`class`, `function`, `method`, `interface`), imports, and call sites. Uses **Tree-sitter** when optional grammar packages are installed, otherwise falls back cleanly to Python `ast` and TypeScript/JavaScript regex extraction.
3. **`store.py`** — SQLite database inside `.contextforge/index.db` storing files, symbols, imports, calls, and an FTS5 BM25 virtual table (`files_fts`).
4. **`graph.py`** — Builds a `networkx.DiGraph` with `file:*`, `sym:*`, and `ext:*` nodes connected by `defines`, `imports`, and `calls` edges. Provides 1-hop neighbor proximity scoring for RAG expansion.
5. **`rag.py`** — `HybridRetriever` combines four signals: FTS5 BM25 keyword score, TF-IDF (or optional Sentence Transformers) semantic score, symbol lookup score, and graph neighbor score, plus a path-match boost.
6. **`optimizer.py`** — Deduplicates retrieved content by SHA-256, packs highest-scoring items into the token budget (truncating cleanly on line boundaries when needed), and produces human-readable selection explanations.
7. **`generator.py`** — Renders `ContextPackage` into Markdown, JSON, or plain text.
8. **`eval.py`** — Computes utilization, redundancy, relevance, latency, and optional precision@k / recall@k.
9. **`llm.py`** — Provider adapters (`none`, `ollama`, `openai`, `anthropic`, `gemini`) with `ExternalLLMConsentError` guard.
10. **`engine.py`** — Facade coordinating all subsystems.
11. **`cli.py` / `api.py` / `mcp_server.py`** — Thin entry points for Typer CLI, FastAPI REST API, and FastMCP server.
