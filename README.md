# ContextForge

Open-source intelligent context engineering engine for AI coding agents, combining code intelligence, dependency graphs, hybrid RAG, and token-aware context optimization.

## Problem Statement

AI coding agents struggle when given either too little repository context (missing dependencies/symbols) or too much (wasting token budgets and degrading accuracy). **ContextForge** solves this locally and deterministically without requiring paid APIs or external databases.

## Features

- **Repository Scanner**: Git-aware scanning with `.gitignore` support (`pathspec`), language detection, binary/size guards, and secret/generated-file exclusions.
- **Code Intelligence**: Extracts classes, functions, methods, interfaces, imports, and call relationships using **Tree-sitter** (with built-in Python AST and TypeScript/JavaScript regex fallbacks).
- **Knowledge Graph**: Builds a **NetworkX** directed graph linking files, symbols, imports, and calls.
- **Hybrid RAG**: Combines SQLite **FTS5 BM25** keyword search, TF-IDF (or optional **Sentence Transformers** local embeddings), symbol matching, and graph neighbor proximity.
- **Task Understanding & Context Optimizer**: Classifies intent, deduplicates identical content, enforces strict token budgets (with clean line-boundary truncation), and explains why each file was selected.
- **Multi-Format Export**: Outputs Markdown, JSON, and plain text.
- **Incremental Indexing**: SHA-256 hashing re-indexes only added, modified, or removed files.
- **Evaluation**: Measures token utilization, redundancy ratio, average relevance, latency, and optional precision@k / recall@k.
- **CLI, REST API & MCP Server**: Typer CLI, FastAPI OpenAPI server, and Model Context Protocol (MCP) tools.
- **React + TypeScript Dashboard**: Responsive 7-tab dashboard in `dashboard/`.
- **LLM Adapters**: OpenAI, Anthropic, Gemini, and Ollama adapters with **explicit consent enforcement** (`allow_external_llm: true`).

## Architecture

```text
Repository ──► Scanner (.gitignore, secret filter)
                  │
                  ▼
              Parser (Tree-sitter / AST / regex fallback)
                  │
         ┌────────┴────────┐
         ▼                 ▼
   SQLite + FTS5     NetworkX Graph
         │                 │
         └────────┬────────┘
                  ▼
        Hybrid RAG Retriever
    (Keyword + Semantic + Symbol + Graph)
                  │
                  ▼
   Context Optimizer (Dedup + Token Budget)
                  │
     ┌────────────┼────────────┐
     ▼            ▼            ▼
  Typer CLI   FastAPI API   MCP Server ──► React Dashboard
```

## Prerequisites

- Python 3.11+
- Node.js 18+ (for the React dashboard)
- Docker (optional)

## Installation

```bash
git clone https://github.com/Yayady1999/contextforge.git
cd contextforge
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

Optional extras:
```bash
pip install -e ".[treesitter]"   # Tree-sitter grammars
pip install -e ".[embeddings]"   # Sentence Transformers local embeddings
pip install -e ".[mcp]"          # Model Context Protocol server
pip install -e ".[all]"          # Everything
```

## Configuration

Run `contextforge init` to create `.contextforge/config.json`:

```json
{
  "default_token_budget": 12000,
  "max_file_size_bytes": 512000,
  "enable_local_embeddings": false,
  "embedding_model": "all-MiniLM-L6-v2",
  "llm_provider": "none",
  "llm_model": null,
  "allow_external_llm": false,
  "extra_ignore_patterns": []
}
```

### LLM Provider Setup

- **Offline (default)**: `llm_provider: "none"` — no API keys or network required.
- **Ollama (local)**: `llm_provider: "ollama"`, `llm_model: "llama3.1"`, optional `OLLAMA_HOST`.
- **External (opt-in)**: Set `allow_external_llm: true` and provide `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GEMINI_API_KEY`. ContextForge raises `ExternalLLMConsentError` if an external provider is requested without explicit consent.

## CLI Usage

```bash
contextforge init
contextforge index .
contextforge status
contextforge ask "Explain authentication"
contextforge prepare "Implement refresh tokens" --budget 12000
contextforge export --format markdown --output context.md
contextforge update
contextforge graph
contextforge serve --host 127.0.0.1 --port 8000
```

## REST API

Start the server with `contextforge serve`. Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Health check & version |
| `POST` | `/api/index` | Trigger full or incremental indexing |
| `GET` | `/api/status` | Repository stats & language breakdown |
| `GET` | `/api/files` | List indexed files |
| `GET` | `/api/symbols?q=` | Search extracted symbols |
| `POST` | `/api/query` | Hybrid RAG query |
| `POST` | `/api/prepare` | Prepare & render optimized context |
| `POST` | `/api/evaluate` | Evaluate retrieval quality & latency |
| `GET` | `/api/graph` | NetworkX graph nodes & edges |
| `GET` | `/api/dependencies?file_path=` | Imports, reverse dependents, and symbols |

## MCP Integration

Install `pip install -e ".[mcp]"` and run `python -m contextforge.mcp_server` to expose four tools to AI coding agents:

- `search_repository(query, token_budget)`
- `lookup_symbol(name, limit)`
- `analyze_dependencies(file_path)`
- `prepare_context(task, token_budget, fmt)`

## Dashboard Setup

```bash
cd dashboard
npm install
npm run dev
```

Open `http://localhost:5173` while `contextforge serve` is running on port `8000`.

## Docker Deployment

```bash
docker compose up --build
```

## Testing

```bash
pytest -v
ruff check src tests
```

## Benchmark Methodology

Use `engine.evaluate(query, token_budget, expected_files)` or `POST /api/evaluate` to measure:
- `token_utilization` (`used_tokens / token_budget`)
- `redundancy_ratio` (`0.0` = zero duplicate content)
- `avg_relevance` (mean combined Hybrid RAG score)
- `latency_ms` (end-to-end retrieval + optimization time)
- `precision_at_k` / `recall_at_k` (when ground-truth `expected_files` are supplied)

## Security

See [SECURITY.md](SECURITY.md). Key safeguards: secret-file exclusions (`.env`, `*.pem`, `*.key`, credentials), path traversal protection, zero code execution during indexing, and explicit opt-in for external LLM providers.

## Troubleshooting & FAQ

- **Empty results on `ask`**: Run `contextforge index .` first.
- **External LLM rejected**: Set `"allow_external_llm": true` in `.contextforge/config.json`.
- **No Tree-sitter installed**: Core automatically falls back to Python AST and TS/JS regex extraction.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

- Additional Tree-sitter grammars (Go, Rust, Java).
- Interactive force-directed SVG graph canvas in the dashboard.
- Persistent vector cache for Sentence Transformers embeddings.

## License

MIT — see [LICENSE](LICENSE).
