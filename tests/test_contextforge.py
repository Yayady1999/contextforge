"""Comprehensive pytest suite for ContextForge (zero paid API keys required)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from contextforge.api import create_app
from contextforge.cli import app as cli_app
from contextforge.engine import ContextForgeEngine
from contextforge.llm import ExternalLLMConsentError, get_llm_adapter
from contextforge.models import ContextForgeConfig, ExportFormat
from contextforge.security import PathTraversalError, is_sensitive_file, resolve_safe_path

runner = CliRunner()


@pytest.fixture()
def sample_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / ".gitignore").write_text("ignored.log\nbuild/\n", encoding="utf-8")
    (repo / ".env").write_text("SECRET_KEY=supersecret\n", encoding="utf-8")
    (repo / "ignored.log").write_text("noise\n", encoding="utf-8")

    (repo / "src" / "auth.py").write_text(
        '''"""Authentication helpers."""
from src.tokens import issue_token

class AuthService:
    def authenticate(self, username: str, password: str) -> str:
        """Verify credentials and issue JWT."""
        return issue_token(username)
''',
        encoding="utf-8",
    )
    (repo / "src" / "tokens.py").write_text(
        '''"""JWT token issuing and refresh helpers."""

def issue_token(user: str) -> str:
    return f"jwt:{user}"

def refresh_token(token: str) -> str:
    return f"refreshed:{token}"
''',
        encoding="utf-8",
    )
    (repo / "src" / "api.ts").write_text(
        '''import { AuthClient } from "./client";

export interface LoginPayload {
  username: string;
  password: string;
}

export async function login(payload: LoginPayload): Promise<string> {
  const client = new AuthClient();
  return client.post("/login", payload);
}
''',
        encoding="utf-8",
    )
    (repo / "src" / "client.ts").write_text(
        '''export class AuthClient {
  post(url: string, body: unknown): string {
    return JSON.stringify({ url, body });
  }
}
''',
        encoding="utf-8",
    )
    yield repo
    shutil.rmtree(repo, ignore_errors=True)


def test_security_exclusions_and_path_traversal(sample_repo: Path) -> None:
    assert is_sensitive_file(".env")
    assert is_sensitive_file("config/secrets.yaml")
    assert is_sensitive_file("keys/id_rsa")
    assert not is_sensitive_file("src/auth.py")

    safe = resolve_safe_path(sample_repo, "src/auth.py")
    assert safe.name == "auth.py"

    with pytest.raises(PathTraversalError):
        resolve_safe_path(sample_repo, "../../etc/passwd")


def test_scan_index_incremental_and_graph(sample_repo: Path) -> None:
    engine = ContextForgeEngine(sample_repo)
    try:
        s1 = engine.index(incremental=True)
        assert s1.indexed >= 4
        assert s1.removed == 0
        paths = {f.path for f in engine.store.list_files()}
        assert ".env" not in paths
        assert "ignored.log" not in paths
        assert "src/auth.py" in paths
        assert "src/api.ts" in paths

        # Incremental re-index skips unchanged files
        s2 = engine.index(incremental=True)
        assert s2.indexed == 0
        assert s2.updated == 0
        assert s2.skipped_unchanged == s1.scanned

        # Modify one file -> only 1 updated
        (sample_repo / "src" / "tokens.py").write_text(
            "def issue_token(u: str) -> str:\n    return u\n\ndef revoke_token(t: str) -> None:\n    pass\n",
            encoding="utf-8",
        )
        s3 = engine.index(incremental=True)
        assert s3.updated == 1

        # Graph checks
        deps = engine.dependencies_of("src/auth.py")
        assert "AuthService" in deps["symbols"]
        assert "src/tokens.py" in deps["imports"]

        # TypeScript parsing
        ts_syms = {s.name for s in engine.store.list_symbols("src/api.ts")}
        assert "login" in ts_syms
        assert "LoginPayload" in ts_syms
    finally:
        engine.close()


def test_hybrid_rag_budget_export_and_eval(sample_repo: Path) -> None:
    engine = ContextForgeEngine(sample_repo)
    try:
        engine.index()
        pkg = engine.prepare("Implement refresh tokens for authentication", token_budget=600)
        assert pkg.used_tokens <= pkg.token_budget
        assert pkg.items
        assert any("tokens.py" in it.file_path or "auth.py" in it.file_path for it in pkg.items)

        md = engine.export("Explain authentication", fmt=ExportFormat.markdown, token_budget=1000)
        assert "# Context Package:" in md
        js = engine.export("Explain authentication", fmt=ExportFormat.json, token_budget=1000)
        assert '"token_budget": 1000' in js
        txt = engine.export("Explain authentication", fmt=ExportFormat.text, token_budget=1000)
        assert "TASK:" in txt

        metrics = engine.evaluate(
            "refresh tokens",
            token_budget=1000,
            expected_files=["src/tokens.py"],
        )
        assert metrics.redundancy_ratio == 0.0
        assert metrics.recall_at_k == 1.0
    finally:
        engine.close()


def test_llm_consent_guard() -> None:
    cfg = ContextForgeConfig(llm_provider="openai", allow_external_llm=False)
    with pytest.raises(ExternalLLMConsentError):
        get_llm_adapter(cfg)

    offline = get_llm_adapter(ContextForgeConfig(llm_provider="none"))
    assert offline.name == "none"


def test_cli_commands(sample_repo: Path) -> None:
    assert runner.invoke(cli_app, ["init", str(sample_repo)]).exit_code == 0
    assert runner.invoke(cli_app, ["index", str(sample_repo)]).exit_code == 0
    assert runner.invoke(cli_app, ["status", str(sample_repo)]).exit_code == 0
    assert runner.invoke(cli_app, ["ask", "Explain authentication", "--path", str(sample_repo)]).exit_code == 0
    assert runner.invoke(cli_app, ["prepare", "Implement refresh tokens", "--budget", "12000", "--path", str(sample_repo)]).exit_code == 0
    assert runner.invoke(cli_app, ["export", "--format", "markdown", "--path", str(sample_repo)]).exit_code == 0
    assert runner.invoke(cli_app, ["update", str(sample_repo)]).exit_code == 0
    assert runner.invoke(cli_app, ["eval", "authentication", "--path", str(sample_repo)]).exit_code == 0
    assert runner.invoke(cli_app, ["graph", str(sample_repo)]).exit_code == 0


def test_fastapi_endpoints(sample_repo: Path) -> None:
    client = TestClient(create_app(sample_repo))
    assert client.get("/health").status_code == 200
    assert client.get("/api/config").status_code == 200
    assert client.post("/api/index", json={"incremental": True}).status_code == 200
    st = client.get("/api/status")
    assert st.status_code == 200
    assert st.json()["indexed_files"] >= 4
    assert client.post("/api/query", json={"query": "authentication"}).status_code == 200
    assert client.post("/api/prepare", json={"task": "refresh tokens", "format": "markdown"}).status_code == 200
    assert client.get("/api/graph").status_code == 200
    assert client.get("/api/dependencies", params={"file_path": "../../etc/passwd"}).status_code == 400
