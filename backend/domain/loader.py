"""Loads and caches the active domain configuration from DOMAIN_CONFIG (YAML or JSON)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

from .schema import DomainConfig, DomainConfigError, parse_domain_config

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT_DIR / ".env", override=False)

DEFAULT_DOMAIN_CONFIG = "domains/ecommerce.yaml"

_CACHE: dict[Path, DomainConfig] = {}
_HASH_CACHE: dict[Path, str] = {}


def resolve_domain_config_path(config_path: str | Path | None = None) -> Path:
    raw = str(config_path if config_path is not None else os.getenv("DOMAIN_CONFIG", DEFAULT_DOMAIN_CONFIG)).strip()
    if not raw:
        raw = DEFAULT_DOMAIN_CONFIG
    p = Path(raw)
    if p.is_absolute():
        return p.resolve()
    root_candidate = (ROOT_DIR / p).resolve()
    if root_candidate.exists():
        return root_candidate
    pkg_candidate = (Path(__file__).resolve().parent / p).resolve()
    if pkg_candidate.exists():
        return pkg_candidate
    return root_candidate


def load_domain_config(config_path: str | Path | None = None, *, reload: bool = False) -> DomainConfig:
    """Load, parse, and strictly validate a YAML or JSON domain configuration file."""
    path = resolve_domain_config_path(config_path)
    if not reload and path in _CACHE:
        return _CACHE[path]

    if not path.exists():
        raise DomainConfigError(f"Domain config file not found: {path}")

    raw_text = path.read_text(encoding="utf-8")
    try:
        if path.suffix.lower() == ".json":
            parsed = json.loads(raw_text)
        else:
            parsed = yaml.safe_load(raw_text)
    except Exception as exc:
        raise DomainConfigError(f"Failed to parse domain config '{path}': {exc}") from exc

    config = parse_domain_config(parsed)
    _CACHE[path] = config
    _HASH_CACHE[path] = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    return config


def get_domain_config(*, reload: bool = False) -> DomainConfig:
    """Return the active DomainConfig pointed to by DOMAIN_CONFIG (default domains/ecommerce.yaml)."""
    return load_domain_config(None, reload=reload)


def get_domain_config_hash() -> str:
    """Return the SHA-256 hex digest of the currently loaded domain config file."""
    path = resolve_domain_config_path()
    if path not in _HASH_CACHE:
        load_domain_config(path, reload=False)
    return _HASH_CACHE.get(path, "")


def clear_domain_config_cache() -> None:
    _CACHE.clear()
    _HASH_CACHE.clear()
