"""SQLite persistence layer with FTS5 keyword search and incremental indexing support."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from contextforge.models import (
    CallRecord,
    FileRecord,
    ImportRecord,
    ParsedFile,
    SymbolKind,
    SymbolRecord,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    language TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    line_count INTEGER NOT NULL,
    token_estimate INTEGER NOT NULL,
    mtime REAL NOT NULL,
    content TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS symbols (
    id TEXT PRIMARY KEY,
    file_path TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    signature TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    docstring TEXT,
    parent TEXT,
    FOREIGN KEY(file_path) REFERENCES files(path) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT NOT NULL,
    module TEXT NOT NULL,
    names_json TEXT NOT NULL,
    line INTEGER NOT NULL,
    FOREIGN KEY(file_path) REFERENCES files(path) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT NOT NULL,
    caller TEXT NOT NULL,
    callee TEXT NOT NULL,
    line INTEGER NOT NULL,
    FOREIGN KEY(file_path) REFERENCES files(path) ON DELETE CASCADE
);

CREATE VIRTUAL TABLE IF NOT EXISTS files_fts USING fts5(
    path,
    content,
    tokenize='porter unicode61'
);

CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file_path);
CREATE INDEX IF NOT EXISTS idx_calls_callee ON calls(callee);
"""


class SQLiteStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON;")
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def get_file_hashes(self) -> dict[str, str]:
        rows = self.conn.execute("SELECT path, sha256 FROM files").fetchall()
        return {str(r["path"]): str(r["sha256"]) for r in rows}

    def upsert_parsed_file(self, parsed: ParsedFile, content: str) -> None:
        f = parsed.file
        with self.conn:
            # Remove prior child rows & FTS entry
            self.conn.execute("DELETE FROM symbols WHERE file_path = ?", (f.path,))
            self.conn.execute("DELETE FROM imports WHERE file_path = ?", (f.path,))
            self.conn.execute("DELETE FROM calls WHERE file_path = ?", (f.path,))
            self.conn.execute("DELETE FROM files_fts WHERE path = ?", (f.path,))

            self.conn.execute(
                """
                INSERT INTO files(path, language, sha256, size_bytes, line_count, token_estimate, mtime, content)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    language=excluded.language,
                    sha256=excluded.sha256,
                    size_bytes=excluded.size_bytes,
                    line_count=excluded.line_count,
                    token_estimate=excluded.token_estimate,
                    mtime=excluded.mtime,
                    content=excluded.content
                """,
                (f.path, f.language, f.sha256, f.size_bytes, f.line_count, f.token_estimate, f.mtime, content),
            )
            self.conn.execute("INSERT INTO files_fts(path, content) VALUES (?, ?)", (f.path, content))

            self.conn.executemany(
                """
                INSERT INTO symbols(id, file_path, name, kind, signature, start_line, end_line, docstring, parent)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (s.id, s.file_path, s.name, s.kind.value, s.signature, s.start_line, s.end_line, s.docstring, s.parent)
                    for s in parsed.symbols
                ],
            )
            self.conn.executemany(
                "INSERT INTO imports(file_path, module, names_json, line) VALUES (?, ?, ?, ?)",
                [(i.file_path, i.module, json.dumps(i.names), i.line) for i in parsed.imports],
            )
            self.conn.executemany(
                "INSERT INTO calls(file_path, caller, callee, line) VALUES (?, ?, ?, ?)",
                [(c.file_path, c.caller, c.callee, c.line) for c in parsed.calls],
            )

    def remove_files(self, paths: list[str]) -> None:
        if not paths:
            return
        with self.conn:
            for p in paths:
                self.conn.execute("DELETE FROM files_fts WHERE path = ?", (p,))
                self.conn.execute("DELETE FROM files WHERE path = ?", (p,))

    def set_last_indexed_at(self) -> str:
        ts = datetime.now(timezone.utc).isoformat()
        with self.conn:
            self.conn.execute(
                "INSERT INTO meta(key, value) VALUES ('last_indexed_at', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (ts,),
            )
        return ts

    def get_last_indexed_at(self) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = 'last_indexed_at'").fetchone()
        return str(row["value"]) if row else None

    def list_files(self) -> list[FileRecord]:
        rows = self.conn.execute(
            "SELECT path, language, sha256, size_bytes, line_count, token_estimate, mtime FROM files ORDER BY path"
        ).fetchall()
        return [FileRecord(**dict(r)) for r in rows]

    def get_file_content(self, path: str) -> str | None:
        row = self.conn.execute("SELECT content FROM files WHERE path = ?", (path,)).fetchone()
        return str(row["content"]) if row else None

    def list_all_file_contents(self) -> dict[str, str]:
        rows = self.conn.execute("SELECT path, content FROM files").fetchall()
        return {str(r["path"]): str(r["content"]) for r in rows}

    def list_symbols(self, file_path: str | None = None) -> list[SymbolRecord]:
        if file_path:
            rows = self.conn.execute("SELECT * FROM symbols WHERE file_path = ?", (file_path,)).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM symbols").fetchall()
        return [
            SymbolRecord(
                id=str(r["id"]),
                file_path=str(r["file_path"]),
                name=str(r["name"]),
                kind=SymbolKind(str(r["kind"])),
                signature=str(r["signature"]),
                start_line=int(r["start_line"]),
                end_line=int(r["end_line"]),
                docstring=r["docstring"],
                parent=r["parent"],
            )
            for r in rows
        ]

    def search_symbols(self, query: str, limit: int = 20) -> list[SymbolRecord]:
        like = f"%{query}%"
        rows = self.conn.execute(
            "SELECT * FROM symbols WHERE name LIKE ? OR signature LIKE ? LIMIT ?",
            (like, like, limit),
        ).fetchall()
        return [
            SymbolRecord(
                id=str(r["id"]),
                file_path=str(r["file_path"]),
                name=str(r["name"]),
                kind=SymbolKind(str(r["kind"])),
                signature=str(r["signature"]),
                start_line=int(r["start_line"]),
                end_line=int(r["end_line"]),
                docstring=r["docstring"],
                parent=r["parent"],
            )
            for r in rows
        ]

    def list_imports(self) -> list[ImportRecord]:
        rows = self.conn.execute("SELECT file_path, module, names_json, line FROM imports").fetchall()
        return [
            ImportRecord(
                file_path=str(r["file_path"]),
                module=str(r["module"]),
                names=json.loads(str(r["names_json"])),
                line=int(r["line"]),
            )
            for r in rows
        ]

    def list_calls(self) -> list[CallRecord]:
        rows = self.conn.execute("SELECT file_path, caller, callee, line FROM calls").fetchall()
        return [
            CallRecord(
                file_path=str(r["file_path"]),
                caller=str(r["caller"]),
                callee=str(r["callee"]),
                line=int(r["line"]),
            )
            for r in rows
        ]

    def fts_search(self, keywords: list[str], limit: int = 30) -> dict[str, float]:
        if not keywords:
            return {}
        safe_terms = ["".join(ch for ch in kw if ch.isalnum() or ch == "_") for kw in keywords]
        safe_terms = [t for t in safe_terms if len(t) >= 2]
        if not safe_terms:
            return {}
        query = " OR ".join(safe_terms)
        try:
            rows = self.conn.execute(
                "SELECT path, bm25(files_fts) AS rank FROM files_fts WHERE files_fts MATCH ? ORDER BY rank LIMIT ?",
                (query, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            return {}
        scores: dict[str, float] = {}
        for r in rows:
            # SQLite bm25 returns negative values (lower is better)
            raw = abs(float(r["rank"]))
            scores[str(r["path"])] = raw
        if scores:
            max_s = max(scores.values()) or 1.0
            scores = {k: v / max_s for k, v in scores.items()}
        return scores
