"""Security helpers: secret exclusion, path traversal protection, and safe file I/O."""

from __future__ import annotations

import fnmatch
from pathlib import Path

SENSITIVE_FILE_PATTERNS: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.env",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "id_rsa",
    "id_rsa.*",
    "id_ed25519",
    "id_ed25519.*",
    "credentials.json",
    "service-account*.json",
    "*.secret",
    "secrets.*",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "*.p8",
    "auth.json",
    "*.tfstate",
    "*.tfstate.*",
    "*.tfvars",
    "*.sqlite",
    "*.sqlite3",
    "*.db",
)

EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".contextforge",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".venv",
        "venv",
        "env",
        "dist",
        "build",
        "coverage",
        ".next",
        ".nuxt",
        "target",
    }
)

GENERATED_FILE_PATTERNS: tuple[str, ...] = (
    "*.min.js",
    "*.min.css",
    "*.map",
    "*.lock",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Cargo.lock",
    "*.pb.go",
    "*_pb2.py",
    "*.pyc",
    "*.pyo",
    "*.so",
    "*.dylib",
    "*.dll",
    "*.wasm",
)


class PathTraversalError(ValueError):
    """Raised when a path escapes the repository root."""


def resolve_safe_path(repo_root: Path, candidate: str | Path) -> Path:
    """Resolve `candidate` relative to `repo_root` and prevent path traversal."""
    root = repo_root.resolve()
    target = (root / candidate).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise PathTraversalError(f"Path '{candidate}' escapes repository root '{root}'") from exc
    return target


def is_sensitive_file(rel_path: str) -> bool:
    """Return True if the relative file path matches a sensitive or secret pattern."""
    name = Path(rel_path).name.lower()
    lower = rel_path.lower().replace("\\", "/")
    for pattern in SENSITIVE_FILE_PATTERNS:
        p = pattern.lower()
        if fnmatch.fnmatch(name, p) or fnmatch.fnmatch(lower, p):
            return True
    return False


def is_generated_file(rel_path: str) -> bool:
    """Return True if the relative file path looks like a generated/lock/binary artifact."""
    name = Path(rel_path).name.lower()
    for pattern in GENERATED_FILE_PATTERNS:
        if fnmatch.fnmatch(name, pattern.lower()):
            return True
    return False


def is_binary_bytes(sample: bytes) -> bool:
    """Heuristic check for binary content."""
    return b"\x00" in sample[:4096]


def safe_read_text(path: Path, max_bytes: int = 512_000) -> str | None:
    """Safely read a UTF-8 text file with size and binary guards. Never executes code."""
    if not path.is_file() or path.is_symlink():
        return None
    try:
        size = path.stat().st_size
        if size > max_bytes:
            return None
        raw = path.read_bytes()
    except OSError:
        return None
    if is_binary_bytes(raw):
        return None
    return raw.decode("utf-8", errors="replace")


def estimate_tokens(text: str) -> int:
    """Fast local token estimate (~4 chars/token)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)
