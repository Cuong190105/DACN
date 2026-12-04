"""Locations and YAML loading. OJ_HOME overrides the project root (default: the repo dir)."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(os.environ.get("OJ_HOME", Path(__file__).resolve().parent.parent))
CONFIG = ROOT / "config"
PROBLEMS = ROOT / "problems"
DATA = ROOT / "data"
_db = os.environ.get("OJ_DB", str(DATA / "oj.sqlite"))
DB_PATH = _db if _db.startswith(("postgresql://", "postgres://")) else Path(_db)   # a URL = PostgreSQL


def load_yaml(path: Path | str) -> dict:
    with open(path) as f:
        return yaml.safe_load(f) or {}


def profiles() -> dict[str, dict]:
    return load_yaml(CONFIG / "profiles.yaml")["profiles"]


def profile(name: str) -> dict:
    p = profiles()
    if name not in p:
        raise KeyError(f"unknown profile {name!r}; known: {', '.join(p)}")
    return dict(p[name], name=name)
