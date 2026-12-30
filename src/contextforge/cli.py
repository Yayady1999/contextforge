"""Typer CLI for ContextForge."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from contextforge.engine import ContextForgeEngine
from contextforge.models import ExportFormat

app = typer.Typer(
    name="contextforge",
    help="Intelligent context engineering engine for AI coding agents.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def init(path: Path = typer.Argument(Path("."), help="Repository path to initialize")) -> None:
    """Initialize ContextForge configuration in the repository."""
    engine = ContextForgeEngine(path)
    try:
        cfg_path = engine.init()
        console.print(f"[green]Initialized ContextForge[/green] at [bold]{cfg_path}[/bold]")
    finally:
        engine.close()


@app.command()
def index(
    path: Path = typer.Argument(Path("."), help="Repository path to index"),
    full: bool = typer.Option(False, "--full", help="Force full re-index instead of incremental"),
) -> None:
    """Scan, parse, and index a repository into SQLite + NetworkX graph."""
    engine = ContextForgeEngine(path)
    try:
        summary = engine.index(incremental=not full)
        console.print(
            f"[green]Indexed[/green] {summary.repo_root} in [bold]{summary.duration_ms}ms[/bold]\n"
            f"  Scanned: {summary.scanned} | Added: {summary.indexed} | Updated: {summary.updated} "
            f"| Removed: {summary.removed} | Unchanged: {summary.skipped_unchanged}\n"
            f"  Symbols: {summary.total_symbols} | Graph: {summary.graph_nodes} nodes, {summary.graph_edges} edges"
        )
    finally:
        engine.close()


@app.command()
def update(path: Path = typer.Argument(Path("."), help="Repository path to incrementally update")) -> None:
    """Incrementally re-index only changed, added, or removed files."""
    index(path=path, full=False)


@app.command()
def status(path: Path = typer.Argument(Path("."), help="Repository path")) -> None:
    """Display repository index status and language breakdown."""
    engine = ContextForgeEngine(path)
    try:
        st = engine.status()
        table = Table(title=f"ContextForge Status — {st.repo_root}")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="bold")
        table.add_row("Indexed files", str(st.indexed_files))
        table.add_row("Total symbols", str(st.total_symbols))
        table.add_row("Total imports", str(st.total_imports))
        table.add_row("Total calls", str(st.total_calls))
        table.add_row("Graph nodes / edges", f"{st.graph_nodes} / {st.graph_edges}")
        table.add_row("Estimated tokens", f"{st.total_tokens:,}")
        table.add_row("Languages", ", ".join(f"{k}:{v}" for k, v in st.languages.items()) or "none")
        table.add_row("Last indexed", st.last_indexed_at or "never")
        table.add_row("Database", st.db_path)
        console.print(table)
    finally:
        engine.close()


@app.command()
def ask(
    query: str = typer.Argument(..., help="Natural-language question about the repository"),
    path: Path = typer.Option(Path("."), "--path", "-p", help="Repository path"),
    budget: int = typer.Option(8000, "--budget", "-b", help="Token budget"),
) -> None:
    """Query the repository using Hybrid RAG and show the most relevant files."""
    engine = ContextForgeEngine(path)
    try:
        pkg = engine.prepare(query, token_budget=budget)
        console.print(
            f"[cyan]Intent:[/cyan] {pkg.task_profile.intent} | "
            f"[cyan]Tokens:[/cyan] {pkg.used_tokens}/{pkg.token_budget} ({pkg.utilization * 100:.1f}%)"
        )
        for item in pkg.items:
            console.print(
                f"  • [bold]{item.file_path}[/bold] (~{item.token_estimate} tok, score={item.scores.combined:.3f}) — {item.reason}"
            )
        if not pkg.items:
            console.print("[yellow]No matching files found. Run `contextforge index .` first.[/yellow]")
    finally:
        engine.close()


@app.command()
def prepare(
    task: str = typer.Argument(..., help="Development task description"),
    budget: int = typer.Option(12000, "--budget", "-b", help="Maximum token budget"),
    path: Path = typer.Option(Path("."), "--path", "-p", help="Repository path"),
    fmt: ExportFormat = typer.Option(ExportFormat.markdown, "--format", "-f", help="Output format"),
) -> None:
    """Prepare a token-optimized context package for a coding task."""
    engine = ContextForgeEngine(path)
    try:
        out = engine.export(task, fmt=fmt, token_budget=budget)
        console.print(out)
    finally:
        engine.close()


@app.command()
def export(
    task: str = typer.Option("Repository overview", "--task", "-t", help="Task to export context for"),
    fmt: ExportFormat = typer.Option(ExportFormat.markdown, "--format", "-f", help="markdown, json, or text"),
    budget: int = typer.Option(12000, "--budget", "-b", help="Token budget"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Write output to file"),
    path: Path = typer.Option(Path("."), "--path", "-p", help="Repository path"),
) -> None:
    """Export optimized context in Markdown, JSON, or plain text."""
    engine = ContextForgeEngine(path)
    try:
        content = engine.export(task, fmt=fmt, token_budget=budget)
        if output:
            output.write_text(content, encoding="utf-8")
            console.print(f"[green]Exported context[/green] to [bold]{output}[/bold]")
        else:
            typer.echo(content)
    finally:
        engine.close()


@app.command()
def graph(
    path: Path = typer.Argument(Path("."), help="Repository path"),
    max_nodes: int = typer.Option(100, "--max-nodes", help="Maximum nodes to emit"),
    as_json: bool = typer.Option(False, "--json", help="Print graph as JSON"),
) -> None:
    """Display dependency and knowledge graph statistics (or JSON payload)."""
    engine = ContextForgeEngine(path)
    try:
        payload = engine.get_graph(max_nodes=max_nodes)
        if as_json:
            typer.echo(json.dumps(payload.model_dump(), indent=2))
            return
        console.print(
            f"[bold]Knowledge Graph[/bold]: {payload.metadata.get('total_nodes', 0)} nodes, "
            f"{payload.metadata.get('total_edges', 0)} edges"
        )
        for edge in payload.edges[:25]:
            console.print(f"  {edge.source} --[{edge.relation}]--> {edge.target}")
        if len(payload.edges) > 25:
            console.print(f"  ... ({len(payload.edges) - 25} more edges)")
    finally:
        engine.close()


@app.command(name="eval")
def eval_cmd(
    query: str = typer.Argument(..., help="Query to evaluate retrieval quality for"),
    budget: int = typer.Option(12000, "--budget", "-b", help="Token budget"),
    path: Path = typer.Option(Path("."), "--path", "-p", help="Repository path"),
) -> None:
    """Evaluate retrieval quality, redundancy, token utilization, and latency."""
    engine = ContextForgeEngine(path)
    try:
        metrics = engine.evaluate(query, token_budget=budget)
        typer.echo(metrics.model_dump_json(indent=2))
    finally:
        engine.close()


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host"),
    port: int = typer.Option(8000, "--port", help="Bind port"),
    path: Path = typer.Option(Path("."), "--path", "-p", help="Repository path"),
) -> None:
    """Start the FastAPI REST server for ContextForge."""
    import uvicorn

    from contextforge.api import create_app

    api = create_app(path)
    uvicorn.run(api, host=host, port=port)


if __name__ == "__main__":
    app()
