"""High-level ContextForgeEngine orchestrating scanning, parsing, graph, storage, RAG, and export."""

from __future__ import annotations

import logging
import time
from collections import Counter
from pathlib import Path

from contextforge.config import get_db_path, load_config, save_config
from contextforge.eval import evaluate_package
from contextforge.generator import export_context
from contextforge.graph import KnowledgeGraph
from contextforge.models import (
    ContextForgeConfig,
    ContextPackage,
    EvalMetrics,
    ExportFormat,
    GraphPayload,
    IndexSummary,
    RepoStatus,
    SymbolRecord,
)
from contextforge.optimizer import optimize_context
from contextforge.parser import parse_file
from contextforge.rag import HybridRetriever
from contextforge.scanner import scan_repository
from contextforge.store import SQLiteStore

logger = logging.getLogger("contextforge")


class ContextForgeEngine:
    def __init__(self, repo_root: Path | str = ".") -> None:
        self.repo_root = Path(repo_root).resolve()
        self.config: ContextForgeConfig = load_config(self.repo_root)
        self.store = SQLiteStore(get_db_path(self.repo_root))
        self.graph = KnowledgeGraph()
        self.retriever = HybridRetriever(
            store=self.store,
            graph=self.graph,
            enable_local_embeddings=self.config.enable_local_embeddings,
            embedding_model=self.config.embedding_model,
        )
        self._rebuild_graph_from_store()

    def close(self) -> None:
        self.store.close()

    def init(self) -> Path:
        return save_config(self.repo_root, self.config)

    def _rebuild_graph_from_store(self) -> None:
        files = self.store.list_files()
        symbols = self.store.list_symbols()
        imports = self.store.list_imports()
        calls = self.store.list_calls()
        self.graph.build(files, symbols, imports, calls)

    def index(self, incremental: bool = True) -> IndexSummary:
        t0 = time.perf_counter()
        scanned = scan_repository(
            self.repo_root,
            max_file_size_bytes=self.config.max_file_size_bytes,
            extra_ignore_patterns=self.config.extra_ignore_patterns,
        )
        existing_hashes = self.store.get_file_hashes() if incremental else {}
        seen_paths: set[str] = set()

        indexed = 0
        updated = 0
        skipped = 0

        for file_rec, content in scanned:
            seen_paths.add(file_rec.path)
            prev_hash = existing_hashes.get(file_rec.path)
            if incremental and prev_hash == file_rec.sha256:
                skipped += 1
                continue
            parsed = parse_file(file_rec, content)
            self.store.upsert_parsed_file(parsed, content)
            if prev_hash is None:
                indexed += 1
            else:
                updated += 1

        removed_paths = [p for p in existing_hashes if p not in seen_paths]
        if removed_paths:
            self.store.remove_files(removed_paths)

        self.store.set_last_indexed_at()
        self._rebuild_graph_from_store()
        duration_ms = round((time.perf_counter() - t0) * 1000, 2)

        logger.info(
            "Indexed %s: scanned=%d indexed=%d updated=%d removed=%d skipped=%d (%.1fms)",
            self.repo_root,
            len(scanned),
            indexed,
            updated,
            len(removed_paths),
            skipped,
            duration_ms,
        )
        return IndexSummary(
            repo_root=str(self.repo_root),
            scanned=len(scanned),
            indexed=indexed,
            updated=updated,
            removed=len(removed_paths),
            skipped_unchanged=skipped,
            duration_ms=duration_ms,
            total_symbols=len(self.store.list_symbols()),
            graph_nodes=self.graph.graph.number_of_nodes(),
            graph_edges=self.graph.graph.number_of_edges(),
        )

    def status(self) -> RepoStatus:
        files = self.store.list_files()
        langs = Counter(f.language for f in files)
        return RepoStatus(
            repo_root=str(self.repo_root),
            indexed_files=len(files),
            total_symbols=len(self.store.list_symbols()),
            total_imports=len(self.store.list_imports()),
            total_calls=len(self.store.list_calls()),
            graph_nodes=self.graph.graph.number_of_nodes(),
            graph_edges=self.graph.graph.number_of_edges(),
            languages=dict(langs.most_common()),
            total_tokens=sum(f.token_estimate for f in files),
            db_path=str(self.store.db_path),
            last_indexed_at=self.store.get_last_indexed_at(),
        )

    def ask(self, query: str, top_k: int = 8) -> ContextPackage:
        profile, candidates = self.retriever.retrieve(query, top_k=top_k)
        return optimize_context(query, profile, candidates, token_budget=self.config.default_token_budget)

    def prepare(self, task: str, token_budget: int | None = None, top_k: int = 16) -> ContextPackage:
        budget = token_budget or self.config.default_token_budget
        profile, candidates = self.retriever.retrieve(task, top_k=top_k)
        return optimize_context(task, profile, candidates, token_budget=budget)

    def export(self, task: str, fmt: ExportFormat = ExportFormat.markdown, token_budget: int | None = None) -> str:
        pkg = self.prepare(task, token_budget=token_budget)
        return export_context(pkg, fmt=fmt)

    def evaluate(
        self,
        query: str,
        token_budget: int | None = None,
        expected_files: list[str] | None = None,
    ) -> EvalMetrics:
        t0 = time.perf_counter()
        pkg = self.prepare(query, token_budget=token_budget)
        latency_ms = (time.perf_counter() - t0) * 1000
        return evaluate_package(pkg, latency_ms=latency_ms, expected_files=expected_files)

    def search_symbols(self, query: str, limit: int = 20) -> list[SymbolRecord]:
        return self.store.search_symbols(query, limit=limit)

    def get_graph(self, max_nodes: int = 200) -> GraphPayload:
        return self.graph.to_payload(max_nodes=max_nodes)

    def dependencies_of(self, file_path: str) -> dict[str, list[str]]:
        return self.graph.dependencies_of(file_path)
