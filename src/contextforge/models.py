"""Pydantic data models for ContextForge."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ExportFormat(str, Enum):
    markdown = "markdown"
    json = "json"
    text = "text"


class SymbolKind(str, Enum):
    function = "function"
    class_ = "class"
    method = "method"
    interface = "interface"
    type_alias = "type"
    variable = "variable"


class FileRecord(BaseModel):
    path: str
    language: str
    sha256: str
    size_bytes: int
    line_count: int
    token_estimate: int
    mtime: float


class SymbolRecord(BaseModel):
    id: str
    file_path: str
    name: str
    kind: SymbolKind
    signature: str
    start_line: int
    end_line: int
    docstring: str | None = None
    parent: str | None = None


class ImportRecord(BaseModel):
    file_path: str
    module: str
    names: list[str] = Field(default_factory=list)
    line: int = 1


class CallRecord(BaseModel):
    file_path: str
    caller: str
    callee: str
    line: int = 1


class ParsedFile(BaseModel):
    file: FileRecord
    symbols: list[SymbolRecord] = Field(default_factory=list)
    imports: list[ImportRecord] = Field(default_factory=list)
    calls: list[CallRecord] = Field(default_factory=list)
    parser: str = "fallback"


class TaskProfile(BaseModel):
    raw_query: str
    keywords: list[str] = Field(default_factory=list)
    symbols: list[str] = Field(default_factory=list)
    intent: str = "general"
    file_hints: list[str] = Field(default_factory=list)


class RetrievalScoreBreakdown(BaseModel):
    keyword: float = 0.0
    semantic: float = 0.0
    symbol: float = 0.0
    graph: float = 0.0
    combined: float = 0.0


class RetrievedItem(BaseModel):
    file_path: str
    symbol_name: str | None = None
    kind: str = "file"
    start_line: int = 1
    end_line: int = 1
    content: str
    token_estimate: int
    scores: RetrievalScoreBreakdown = Field(default_factory=RetrievalScoreBreakdown)
    reason: str = ""


class ContextPackage(BaseModel):
    task: str
    task_profile: TaskProfile
    token_budget: int
    used_tokens: int
    utilization: float
    items: list[RetrievedItem] = Field(default_factory=list)
    excluded_count: int = 0
    deduplicated_count: int = 0
    generated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    explanation: list[str] = Field(default_factory=list)


class RepoStatus(BaseModel):
    repo_root: str
    indexed_files: int
    total_symbols: int
    total_imports: int
    total_calls: int
    graph_nodes: int
    graph_edges: int
    languages: dict[str, int] = Field(default_factory=dict)
    total_tokens: int
    db_path: str
    last_indexed_at: str | None = None


class IndexSummary(BaseModel):
    repo_root: str
    scanned: int
    indexed: int
    updated: int
    removed: int
    skipped_unchanged: int
    duration_ms: float
    total_symbols: int
    graph_nodes: int
    graph_edges: int


class EvalMetrics(BaseModel):
    query: str
    retrieved_count: int
    token_budget: int
    used_tokens: int
    token_utilization: float
    redundancy_ratio: float
    avg_relevance: float
    latency_ms: float
    precision_at_k: float | None = None
    recall_at_k: float | None = None


class GraphNode(BaseModel):
    id: str
    label: str
    type: str
    file_path: str | None = None
    language: str | None = None


class GraphEdge(BaseModel):
    source: str
    target: str
    relation: str


class GraphPayload(BaseModel):
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ContextForgeConfig(BaseModel):
    default_token_budget: int = 12000
    max_file_size_bytes: int = 512_000
    enable_local_embeddings: bool = False
    embedding_model: str = "all-MiniLM-L6-v2"
    llm_provider: str = "none"
    llm_model: str | None = None
    allow_external_llm: bool = False
    default_format: ExportFormat = ExportFormat.markdown
    extra_ignore_patterns: list[str] = Field(default_factory=list)
