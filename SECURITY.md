# Security Policy

## Built-in Protections

- **Secret & sensitive-file exclusions**: `.env`, `*.pem`, `*.key`, `*.p12`, `id_rsa`, `credentials.json`, `.npmrc`, `.pypirc`, and database files are never indexed.
- **Path traversal protection**: `resolve_safe_path()` enforces that all accessed paths stay within the repository root.
- **No code execution**: Indexed source files are parsed statically and never executed or imported.
- **Explicit consent for external LLMs**: External providers (OpenAI, Anthropic, Gemini) raise `ExternalLLMConsentError` unless `allow_external_llm: true` is explicitly set in `.contextforge/config.json`.
- **Local-first storage**: All index data stays in `.contextforge/index.db` inside the repository directory.

## Reporting a Vulnerability

Please open a private security advisory on GitHub rather than filing a public issue with exploit details.
