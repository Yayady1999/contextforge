"""NetworkX knowledge graph representing files, symbols, imports, and call relationships."""

from __future__ import annotations

from pathlib import Path

import networkx as nx

from contextforge.models import (
    CallRecord,
    FileRecord,
    GraphEdge,
    GraphNode,
    GraphPayload,
    ImportRecord,
    SymbolRecord,
)


class KnowledgeGraph:
    def __init__(self) -> None:
        self.graph = nx.DiGraph()

    def clear(self) -> None:
        self.graph.clear()

    def build(
        self,
        files: list[FileRecord],
        symbols: list[SymbolRecord],
        imports: list[ImportRecord],
        calls: list[CallRecord],
    ) -> None:
        self.graph.clear()
        file_paths = {f.path for f in files}
        stem_to_path: dict[str, str] = {}
        for f in files:
            p = Path(f.path)
            stem_to_path[p.stem] = f.path
            stem_to_path[p.with_suffix("").as_posix().replace("/", ".")] = f.path
            self.graph.add_node(
                f"file:{f.path}",
                label=p.name,
                type="file",
                file_path=f.path,
                language=f.language,
            )

        symbol_by_name: dict[str, list[str]] = {}
        for s in symbols:
            nid = f"sym:{s.id}"
            self.graph.add_node(
                nid,
                label=s.name,
                type=s.kind.value,
                file_path=s.file_path,
                language=None,
            )
            self.graph.add_edge(f"file:{s.file_path}", nid, relation="defines")
            symbol_by_name.setdefault(s.name, []).append(nid)

        for imp in imports:
            src_node = f"file:{imp.file_path}"
            target_path = self._resolve_import(imp.module, file_paths, stem_to_path)
            if target_path and target_path != imp.file_path:
                self.graph.add_edge(src_node, f"file:{target_path}", relation="imports")
            elif imp.module:
                ext_node = f"ext:{imp.module}"
                if ext_node not in self.graph:
                    self.graph.add_node(ext_node, label=imp.module, type="external", file_path=None, language=None)
                self.graph.add_edge(src_node, ext_node, relation="imports")

        for call in calls:
            src_file_node = f"file:{call.file_path}"
            targets = symbol_by_name.get(call.callee, [])
            for tgt_id in targets[:3]:
                if tgt_id in self.graph:
                    self.graph.add_edge(src_file_node, tgt_id, relation="calls")

    @staticmethod
    def _resolve_import(
        module: str,
        file_paths: set[str],
        stem_to_path: dict[str, str],
    ) -> str | None:
        cleaned = module.strip().strip("'\"")
        if not cleaned:
            return None
        # Exact suffix match
        normalized = cleaned.replace(".", "/").lstrip("./")
        for fp in file_paths:
            no_ext = fp.rsplit(".", 1)[0]
            if no_ext == normalized or no_ext.endswith(f"/{normalized}"):
                return fp
        if cleaned in stem_to_path:
            return stem_to_path[cleaned]
        last = cleaned.split(".")[-1].split("/")[-1]
        return stem_to_path.get(last)

    def neighbor_files(self, seed_files: set[str], max_hops: int = 1) -> dict[str, float]:
        """Return neighboring file paths with decaying proximity scores."""
        scores: dict[str, float] = {}
        undirected = self.graph.to_undirected(as_view=True)

        for fp in seed_files:
            start = f"file:{fp}"
            if start not in undirected:
                continue
            lengths = nx.single_source_shortest_path_length(undirected, start, cutoff=max_hops + 1)
            for node, dist in lengths.items():
                if dist == 0:
                    continue
                data = self.graph.nodes.get(node, {})
                nfp = data.get("file_path")
                if nfp and nfp not in seed_files:
                    score = 1.0 / (dist + 0.5)
                    if score > scores.get(nfp, 0.0):
                        scores[nfp] = score
        return scores

    def dependencies_of(self, file_path: str) -> dict[str, list[str]]:
        node = f"file:{file_path}"
        if node not in self.graph:
            return {"imports": [], "imported_by": [], "symbols": []}
        imports = [
            str(self.graph.nodes[t].get("file_path") or self.graph.nodes[t].get("label"))
            for _, t, d in self.graph.out_edges(node, data=True)
            if d.get("relation") == "imports"
        ]
        imported_by = [
            str(self.graph.nodes[s].get("file_path"))
            for s, _, d in self.graph.in_edges(node, data=True)
            if d.get("relation") == "imports" and self.graph.nodes[s].get("file_path")
        ]
        symbols = [
            str(self.graph.nodes[t].get("label"))
            for _, t, d in self.graph.out_edges(node, data=True)
            if d.get("relation") == "defines"
        ]
        return {"imports": sorted(set(imports)), "imported_by": sorted(set(imported_by)), "symbols": symbols}

    def to_payload(self, max_nodes: int = 200) -> GraphPayload:
        nodes: list[GraphNode] = []
        included: set[str] = set()
        for nid, data in list(self.graph.nodes(data=True))[:max_nodes]:
            included.add(nid)
            nodes.append(
                GraphNode(
                    id=nid,
                    label=str(data.get("label", nid)),
                    type=str(data.get("type", "unknown")),
                    file_path=data.get("file_path"),
                    language=data.get("language"),
                )
            )
        edges = [
            GraphEdge(source=s, target=t, relation=str(d.get("relation", "related")))
            for s, t, d in self.graph.edges(data=True)
            if s in included and t in included
        ]
        return GraphPayload(
            nodes=nodes,
            edges=edges,
            metadata={"total_nodes": self.graph.number_of_nodes(), "total_edges": self.graph.number_of_edges()},
        )
