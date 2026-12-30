"""FastAPI REST API for ContextForge."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from contextforge import __version__
from contextforge.engine import ContextForgeEngine
from contextforge.generator import export_context
from contextforge.models import (
    ContextPackage,
    EvalMetrics,
    ExportFormat,
    GraphPayload,
    IndexSummary,
    RepoStatus,
    SymbolRecord,
)
from contextforge.security import PathTraversalError, resolve_safe_path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("contextforge.api")


class IndexRequest(BaseModel):
    incremental: bool = True


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(8, ge=1, le=50)
    token_budget: int = Field(12000, ge=100, le=200000)


class PrepareRequest(BaseModel):
    task: str = Field(..., min_length=1, max_length=4000)
    token_budget: int = Field(12000, ge=100, le=200000)
    top_k: int = Field(16, ge=1, le=50)
    format: ExportFormat = ExportFormat.json


def create_app(repo_root: Path | str = ".") -> FastAPI:
    app = FastAPI(
        title="ContextForge API",
        version=__version__,
        description="Intelligent context engineering engine for AI coding agents.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    engine = ContextForgeEngine(repo_root)
    app.state.engine = engine

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.post("/api/index", response_model=IndexSummary)
    def index_repo(body: IndexRequest = IndexRequest()) -> IndexSummary:
        try:
            return engine.index(incremental=body.incremental)
        except Exception as exc:
            logger.exception("Indexing failed")
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/status", response_model=RepoStatus)
    def repo_status() -> RepoStatus:
        return engine.status()

    @app.get("/api/config")
    def get_config() -> dict[str, object]:
        return engine.config.model_dump()

    @app.get("/api/files")
    def list_files() -> list[dict[str, object]]:
        return [f.model_dump() for f in engine.store.list_files()]

    @app.get("/api/symbols", response_model=list[SymbolRecord])
    def search_symbols(
        q: str = Query("", description="Symbol name filter"),
        limit: int = Query(50, ge=1, le=200),
    ) -> list[SymbolRecord]:
        if not q.strip():
            return engine.store.list_symbols()[:limit]
        return engine.search_symbols(q, limit=limit)

    @app.post("/api/query", response_model=ContextPackage)
    def query_repo(body: QueryRequest) -> ContextPackage:
        return engine.prepare(body.query, token_budget=body.token_budget, top_k=body.top_k)

    @app.post("/api/prepare")
    def prepare_context(body: PrepareRequest) -> dict[str, object]:
        pkg = engine.prepare(body.task, token_budget=body.token_budget, top_k=body.top_k)
        return {
            "package": pkg.model_dump(),
            "rendered": export_context(pkg, fmt=body.format),
            "format": body.format.value,
        }

    @app.post("/api/evaluate", response_model=EvalMetrics)
    def evaluate_query(body: QueryRequest) -> EvalMetrics:
        return engine.evaluate(body.query, token_budget=body.token_budget)

    @app.get("/api/graph", response_model=GraphPayload)
    def get_graph(max_nodes: int = Query(200, ge=10, le=1000)) -> GraphPayload:
        return engine.get_graph(max_nodes=max_nodes)

    @app.get("/api/dependencies")
    def get_dependencies(file_path: str = Query(..., description="Relative file path")) -> dict[str, list[str]]:
        try:
            resolve_safe_path(engine.repo_root, file_path)
        except PathTraversalError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return engine.dependencies_of(file_path)

    return app


app = create_app()
