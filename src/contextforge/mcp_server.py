"""MCP (Model Context Protocol) server exposing ContextForge tools to AI coding agents."""

from __future__ import annotations

import json
from pathlib import Path

from contextforge.engine import ContextForgeEngine
from contextforge.models import ExportFormat


def create_mcp_server(repo_root: Path | str = "."):
    """Create a FastMCP server if the optional `mcp` SDK is installed."""
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "MCP SDK is not installed. Install with: pip install 'contextforge[mcp]'"
        ) from exc

    engine = ContextForgeEngine(repo_root)
    mcp = FastMCP("ContextForge")

    @mcp.tool()
    def search_repository(query: str, token_budget: int = 8000) -> str:
        """Search the indexed repository using Hybrid RAG (keyword, semantic, symbol, graph)."""
        return engine.export(query, fmt=ExportFormat.markdown, token_budget=token_budget)

    @mcp.tool()
    def lookup_symbol(name: str, limit: int = 20) -> str:
        """Look up classes, functions, methods, and interfaces matching `name`."""
        symbols = engine.search_symbols(name, limit=limit)
        return json.dumps([s.model_dump() for s in symbols], indent=2)

    @mcp.tool()
    def analyze_dependencies(file_path: str) -> str:
        """Return imports, reverse dependents (imported_by), and defined symbols for a file."""
        return json.dumps(engine.dependencies_of(file_path), indent=2)

    @mcp.tool()
    def prepare_context(task: str, token_budget: int = 12000, fmt: str = "markdown") -> str:
        """Generate a token-optimized context package for a development task."""
        export_fmt = ExportFormat(fmt) if fmt in ("markdown", "json", "text") else ExportFormat.markdown
        return engine.export(task, fmt=export_fmt, token_budget=token_budget)

    return mcp


def main() -> None:
    mcp = create_mcp_server(".")
    mcp.run()


if __name__ == "__main__":
    main()
