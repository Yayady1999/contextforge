"""Git-aware repository scanner respecting .gitignore, secret exclusions, and size limits."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pathspec

from contextforge.models import FileRecord
from contextforge.security import (
    EXCLUDED_DIRS,
    estimate_tokens,
    is_generated_file,
    is_sensitive_file,
    safe_read_text,
)

LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".sql": "sql",
    ".sh": "shell",
    ".bash": "shell",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".json": "json",
    ".md": "markdown",
    ".html": "html",
    ".css": "css",
    ".scss": "css",
    ".dockerfile": "dockerfile",
}


def detect_language(path: Path) -> str:
    name_lower = path.name.lower()
    if name_lower == "dockerfile" or name_lower.startswith("dockerfile."):
        return "dockerfile"
    return LANGUAGE_MAP.get(path.suffix.lower(), "text")


def load_gitignore_spec(repo_root: Path, extra_patterns: list[str] | None = None) -> pathspec.PathSpec:
    lines: list[str] = []
    gitignore = repo_root / ".gitignore"
    if gitignore.is_file():
        try:
            lines.extend(gitignore.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            pass
    if extra_patterns:
        lines.extend(extra_patterns)
    return pathspec.PathSpec.from_lines("gitwildmatch", lines)


def scan_repository(
    repo_root: Path,
    max_file_size_bytes: int = 512_000,
    extra_ignore_patterns: list[str] | None = None,
) -> list[tuple[FileRecord, str]]:
    """Scan a repository and return (FileRecord, content) pairs for eligible source files."""
    root = repo_root.resolve()
    spec = load_gitignore_spec(root, extra_ignore_patterns)
    results: list[tuple[FileRecord, str]] = []

    for dirpath, dirnames, filenames in os.walk(root):
        dir_path = Path(dirpath)
        rel_dir = dir_path.relative_to(root)

        # Prune excluded directories in-place for speed
        dirnames[:] = [
            d
            for d in sorted(dirnames)
            if d not in EXCLUDED_DIRS
            and not spec.match_file(str(rel_dir / d) + "/" if str(rel_dir) != "." else f"{d}/")
        ]

        for filename in sorted(filenames):
            file_path = dir_path / filename
            rel_path = file_path.relative_to(root).as_posix()

            if spec.match_file(rel_path):
                continue
            if is_sensitive_file(rel_path) or is_generated_file(rel_path):
                continue

            content = safe_read_text(file_path, max_bytes=max_file_size_bytes)
            if content is None:
                continue

            try:
                stat = file_path.stat()
            except OSError:
                continue

            sha = hashlib.sha256(content.encode("utf-8")).hexdigest()
            record = FileRecord(
                path=rel_path,
                language=detect_language(file_path),
                sha256=sha,
                size_bytes=stat.st_size,
                line_count=content.count("\n") + (1 if content else 0),
                token_estimate=estimate_tokens(content),
                mtime=stat.st_mtime,
            )
            results.append((record, content))

    return results
