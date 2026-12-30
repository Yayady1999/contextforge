"""Evaluation metrics for retrieval quality, relevance, redundancy, token utilization, and latency."""

from __future__ import annotations

import hashlib

from contextforge.models import ContextPackage, EvalMetrics


def evaluate_package(
    package: ContextPackage,
    latency_ms: float,
    expected_files: list[str] | None = None,
) -> EvalMetrics:
    items = package.items
    hashes = [hashlib.sha256(it.content.strip().encode("utf-8")).hexdigest() for it in items]
    unique_count = len(set(hashes))
    redundancy_ratio = 0.0 if not items else round(1.0 - (unique_count / len(items)), 4)

    avg_relevance = (
        round(sum(it.scores.combined for it in items) / len(items), 4) if items else 0.0
    )

    precision_at_k: float | None = None
    recall_at_k: float | None = None
    if expected_files:
        expected = set(expected_files)
        retrieved = {it.file_path for it in items}
        hits = len(expected & retrieved)
        precision_at_k = round(hits / len(retrieved), 4) if retrieved else 0.0
        recall_at_k = round(hits / len(expected), 4) if expected else 0.0

    return EvalMetrics(
        query=package.task,
        retrieved_count=len(items),
        token_budget=package.token_budget,
        used_tokens=package.used_tokens,
        token_utilization=package.utilization,
        redundancy_ratio=redundancy_ratio,
        avg_relevance=avg_relevance,
        latency_ms=round(latency_ms, 2),
        precision_at_k=precision_at_k,
        recall_at_k=recall_at_k,
    )
