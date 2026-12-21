"""Role definitions, environment secret/PIN configuration, and PolicyDecision model."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from ...domain import get_domain_config, resolve_domain_config_path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
load_dotenv(ROOT_DIR / ".env", override=False)

ROLES: tuple[str, ...] = ()
ROLE_PROFILES: dict[str, dict[str, Any]] = {}
DEMO_CREDENTIALS: dict[str, dict[str, Any]] = {}
_SYNCED_DOMAIN_PATH: Path | None = None


def _sync_roles_from_config(*, force: bool = False) -> None:
    global ROLES, _SYNCED_DOMAIN_PATH
    current_path = resolve_domain_config_path()
    if not force and _SYNCED_DOMAIN_PATH == current_path and ROLES:
        return
    cfg = get_domain_config()
    ROLES = cfg.roles
    ROLE_PROFILES.clear()
    DEMO_CREDENTIALS.clear()
    for role_name in cfg.roles:
        r_cfg = cfg.role_configs[role_name]
        ROLE_PROFILES[role_name] = r_cfg.to_profile_dict()
        DEMO_CREDENTIALS[role_name] = {
            "operator_ids": list(r_cfg.operator_ids),
            "display_id": r_cfg.display_id,
            "pin_env": r_cfg.pin_env,
        }
    _SYNCED_DOMAIN_PATH = current_path
    pdp_pkg = sys.modules.get("backend.policy.pdp")
    if pdp_pkg is not None:
        pdp_pkg.ROLES = ROLES


_sync_roles_from_config(force=True)


def get_demo_pin(role: str) -> str:
    _sync_roles_from_config()
    spec = DEMO_CREDENTIALS.get(validate_role(role))
    if not spec:
        return ""
    return os.getenv(str(spec["pin_env"]), "").strip()


def is_demo_switch_allowed() -> bool:
    return os.getenv("ALLOW_DEMO_SWITCH", "false").strip().lower() == "true"


def get_session_secret() -> str:
    secret = os.getenv("RBAC_SESSION_SECRET", "")
    if not secret:
        raise RuntimeError(
            "Missing RBAC_SESSION_SECRET: set RBAC_SESSION_SECRET in environment or .env (minimum 32 bytes)."
        )
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError(
            "Invalid RBAC_SESSION_SECRET: secret must be at least 32 bytes long."
        )
    return secret


SESSION_SECRET = get_session_secret()


def validate_role(role: str) -> str:
    _sync_roles_from_config()
    normalized = (role or "").strip().lower()
    if normalized not in ROLES:
        raise ValueError(f"Unknown role '{role}'. Expected one of: {', '.join(ROLES)}")
    return normalized


@dataclass
class PolicyDecision:
    allowed: bool
    role: str
    action: str
    resource: str
    reason: str
    allowed_doc_types: list[str]
    allowed_schema_relations: list[str]
    projected_columns: list[str]
