"""Configuration management stored inside .contextforge/config.json."""

from __future__ import annotations

import json
from pathlib import Path

from contextforge.models import ContextForgeConfig

CONFIG_DIR = ".contextforge"
CONFIG_FILE = "config.json"
DB_FILE = "index.db"


def get_config_dir(repo_root: Path) -> Path:
    return repo_root.resolve() / CONFIG_DIR


def get_config_path(repo_root: Path) -> Path:
    return get_config_dir(repo_root) / CONFIG_FILE


def get_db_path(repo_root: Path) -> Path:
    return get_config_dir(repo_root) / DB_FILE


def load_config(repo_root: Path) -> ContextForgeConfig:
    path = get_config_path(repo_root)
    if not path.is_file():
        return ContextForgeConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return ContextForgeConfig.model_validate(data)
    except Exception:
        return ContextForgeConfig()


def save_config(repo_root: Path, config: ContextForgeConfig) -> Path:
    cfg_dir = get_config_dir(repo_root)
    cfg_dir.mkdir(parents=True, exist_ok=True)
    path = cfg_dir / CONFIG_FILE
    path.write_text(config.model_dump_json(indent=2), encoding="utf-8")
    return path
