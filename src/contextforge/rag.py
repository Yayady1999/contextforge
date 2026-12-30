"""Hybrid RAG retrieval combining keyword (FTS5), semantic (TF-IDF or local embeddings),
symbol matching, and NetworkX graph proximity.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from contextforge.graph import KnowledgeGraph
from contextforge.models import (
    RetrievalScoreBreakdown,
    RetrievedItem,
    TaskProfile,
)
from contextforge.security import estimate_tokens
from contextforge.store import SQLiteStore

_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,}")
_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "into", "about",
        "how", "what", "where", "when", "does", "make", "add", "implement",
        "explain", "update", "fix", "create", "build", "using", "use", "all",
    }
)


def understand_task(query: str) -> TaskProfile:
    """Analyze a natural-language development task into keywords, symbol hints, and intent."""
    tokens = _WORD_RE.findall(query)
    keywords: list[str] = []
    symbols: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low in _STOPWORDS:
            continue
        keywords.append(low)
        if any(c.isupper() for c in tok[1:]) or "_" in tok:
            symbols.append(tok)

    qlow = query.lower()
    if any(w in qlow for w in ("explain", "how", "understand", "what", "describe")):
        intent = "explain"
    elif any(w in qlow for w in ("fix", "bug", "error", "debug", "issue")):
        intent = "debug"
    elif any(w in qlow for w in ("refactor", "clean", "optimize", "rename")):
        intent = "refactor"
    elif any(w in qlow for w in ("test", "pytest", "spec", "coverage")):
        intent = "test"
    elif any(w in qlow for w in ("implement", "add", "create", "build", "support")):
        intent = "implement"
    else:
        intent = "general"

    file_hints = [t for t in query.split() if "/" in t or t.endswith((".py", ".ts", ".tsx", ".js", ".md"))]
    return TaskProfile(
        raw_query=query,
        keywords=list(dict.fromkeys(keywords)),
        symbols=list(dict.fromkeys(symbols)),
        intent=intent,
        file_hints=file_hints,
    )


def _tfidf_cosine_scores(query: str, docs: dict[str, str]) -> dict[str, float]:
    """Zero-dependency local semantic-like similarity using TF-IDF cosine similarity."""
    if not docs:
        return {}
    q_terms = [t.lower() for t in _WORD_RE.findall(query) if t.lower() not in _STOPWORDS]
    if not q_terms:
        return {}

    n_docs = len(docs)
    doc_tfs: dict[str, Counter[str]] = {}
    df: Counter[str] = Counter()
    for path, content in docs.items():
        terms = [t.lower() for t in _WORD_RE.findall(content)]
        tf = Counter(terms)
        doc_tfs[path] = tf
        for term in set(terms):
            df[term] += 1

    def idf(term: str) -> float:
        return math.log((1 + n_docs) / (1 + df.get(term, 0))) + 1.0

    q_tf = Counter(q_terms)
    q_vec = {t: (c / len(q_terms)) * idf(t) for t, c in q_tf.items()}
    q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

    scores: dict[str, float] = {}
    for path, tf in doc_tfs.items():
        total = sum(tf.values()) or 1
        dot = 0.0
        for t, qv in q_vec.items():
            if t in tf:
                dot += qv * ((tf[t] / total) * idf(t))
        if dot > 0:
            d_norm = math.sqrt(sum(((c / total) * idf(t)) ** 2 for t, c in tf.items())) or 1.0
            scores[path] = dot / (q_norm * d_norm)

    if scores:
        max_s = max(scores.values()) or 1.0
        scores = {k: v / max_s for k, v in scores.items()}
    return scores


class HybridRetriever:
    def __init__(
        self,
        store: SQLiteStore,
        graph: KnowledgeGraph,
        enable_local_embeddings: bool = False,
        embedding_model: str = "all-MiniLM-L6-v2",
    ) -> None:
        self.store = store
        self.graph = graph
        self.enable_local_embeddings = enable_local_embeddings
        self.embedding_model = embedding_model
        self._embedder = None

    def _get_embedder(self):
        if not self.enable_local_embeddings:
            return None
        if self._embedder is None:
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore

                self._embedder = SentenceTransformer(self.embedding_model)
            except Exception:
                self._embedder = False
        return self._embedder if self._embedder else None

    def _semantic_scores(self, query: str, docs: dict[str, str]) -> dict[str, float]:
        embedder = self._get_embedder()
        if embedder is not None and docs:
            try:
                import numpy as np  # type: ignore

                paths = list(docs.keys())
                texts = [docs[p][:4000] for p in paths]
                q_vec = embedder.encode([query], normalize_embeddings=True)[0]
                d_vecs = embedder.encode(texts, normalize_embeddings=True)
                sims = np.dot(d_vecs, q_vec)
                raw = {paths[i]: max(0.0, float(sims[i])) for i in range(len(paths))}
                max_s = max(raw.values()) or 1.0
                return {k: v / max_s for k, v in raw.items()}
            except Exception:
                pass
        return _tfidf_cosine_scores(query, docs)

    def retrieve(
        self,
        query: str,
        top_k: int = 12,
        weights: tuple[float, float, float, float] = (0.35, 0.30, 0.20, 0.15),
    ) -> tuple[TaskProfile, list[RetrievedItem]]:
        profile = understand_task(query)
        docs = self.store.list_all_file_contents()
        if not docs:
            return profile, []

        kw_scores = self.store.fts_search(profile.keywords, limit=40)
        sem_scores = self._semantic_scores(query, docs)

        sym_scores: dict[str, float] = {}
        matched_symbols_by_file: dict[str, list[str]] = {}
        search_terms = profile.symbols or profile.keywords
        for term in search_terms[:8]:
            for sym in self.store.search_symbols(term, limit=10):
                sym_scores[sym.file_path] = sym_scores.get(sym.file_path, 0.0) + 1.0
                matched_symbols_by_file.setdefault(sym.file_path, []).append(sym.name)
        if sym_scores:
            max_sym = max(sym_scores.values()) or 1.0
            sym_scores = {k: v / max_sym for k, v in sym_scores.items()}

        # Path hint boost
        hint_boost: dict[str, float] = {}
        for fp in docs:
            fp_low = fp.lower()
            for kw in profile.keywords:
                if kw in fp_low:
                    hint_boost[fp] = min(1.0, hint_boost.get(fp, 0.0) + 0.35)

        # Graph proximity from top seed files
        seed_candidates = sorted(
            docs.keys(),
            key=lambda p: kw_scores.get(p, 0.0) + sym_scores.get(p, 0.0) + hint_boost.get(p, 0.0),
            reverse=True,
        )[:4]
        seed_set = {p for p in seed_candidates if (kw_scores.get(p, 0.0) + sym_scores.get(p, 0.0) + hint_boost.get(p, 0.0)) > 0}
        graph_scores = self.graph.neighbor_files(seed_set, max_hops=1) if seed_set else {}

        wk, ws, wsym, wg = weights
        items: list[RetrievedItem] = []
        for fp, content in docs.items():
            k = kw_scores.get(fp, 0.0)
            s = sem_scores.get(fp, 0.0)
            sy = sym_scores.get(fp, 0.0)
            g = graph_scores.get(fp, 0.0)
            hb = hint_boost.get(fp, 0.0)
            combined = wk * k + ws * s + wsym * sy + wg * g + 0.2 * hb
            if combined <= 0.01:
                continue

            reasons: list[str] = []
            if k > 0.2:
                reasons.append(f"keyword={k:.2f}")
            if s > 0.2:
                reasons.append(f"semantic={s:.2f}")
            if sy > 0:
                syms = ", ".join(dict.fromkeys(matched_symbols_by_file.get(fp, [])[:3]))
                reasons.append(f"symbols=[{syms}]")
            if g > 0:
                reasons.append(f"graph_neighbor={g:.2f}")
            if hb > 0:
                reasons.append("path_match")

            line_count = content.count("\n") + 1
            items.append(
                RetrievedItem(
                    file_path=fp,
                    kind="file",
                    start_line=1,
                    end_line=line_count,
                    content=content,
                    token_estimate=estimate_tokens(content),
                    scores=RetrievalScoreBreakdown(
                        keyword=round(k, 4),
                        semantic=round(s, 4),
                        symbol=round(sy, 4),
                        graph=round(g, 4),
                        combined=round(combined, 4),
                    ),
                    reason=", ".join(reasons) or "general_match",
                )
            )

        items.sort(key=lambda it: it.scores.combined, reverse=True)
        return profile, items[:top_k]
