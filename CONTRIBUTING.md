# Contributing to ContextForge

Thank you for your interest in contributing!

## Local Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
ruff check src tests
```

## Guidelines

- Keep core functionality independent of paid APIs and external databases.
- Add pytest coverage for new features and bug fixes.
- Run `ruff check src tests` before opening a pull request.
- Document only implemented behavior.
