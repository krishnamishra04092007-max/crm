"""Temporary session/CAPTCHA crypto helpers (moving to backend/policy/pep/session.py in Module 6)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from typing import Any

from ..policy.pdp import (
    RAG_DOC_TYPES_BY_ROLE,
    SCHEMA_RELATIONS_BY_ROLE,
    get_session_secret,
    validate_role,
)

SESSION_TTL_SECONDS = 3600 * 8
CAPTCHA_TTL_SECONDS = 300
CAPTCHA_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

_CAPTCHA_LOCK = threading.Lock()
_CAPTCHA_STORE: dict[str, tuple[str, int]] = {}


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def sign_payload(payload: dict[str, Any]) -> str:
    secret = get_session_secret()
    body = _b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64u_encode(
        hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    return f"{body}.{sig}"


def verify_signed_payload(token: str) -> dict[str, Any]:
    secret = get_session_secret()
    if not token or "." not in token:
        raise ValueError("Invalid token format.")
    body, sig = token.split(".", 1)
    expected = _b64u_encode(
        hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig, expected):
        raise ValueError("Token signature verification failed.")
    payload = json.loads(_b64u_decode(body).decode("utf-8"))
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ValueError("Token has expired.")
    return payload


def _prune_expired_captchas(now: int) -> None:
    expired = [k for k, (_, exp) in _CAPTCHA_STORE.items() if exp < now]
    for k in expired:
        _CAPTCHA_STORE.pop(k, None)


def generate_captcha_challenge() -> dict[str, str]:
    code = "".join(secrets.choice(CAPTCHA_ALPHABET) for _ in range(6))
    now = int(time.time())
    exp = now + CAPTCHA_TTL_SECONDS
    challenge_id = secrets.token_urlsafe(24)
    with _CAPTCHA_LOCK:
        _prune_expired_captchas(now)
        _CAPTCHA_STORE[challenge_id] = (code, exp)

    token = sign_payload({"kind": "captcha", "jti": challenge_id, "exp": exp})

    chars_svg = []
    for idx, ch in enumerate(code):
        x = 22 + idx * 32
        y = 30 + (secrets.randbelow(9) - 4)
        rot = secrets.randbelow(21) - 10
        chars_svg.append(
            f'<text x="{x}" y="{y}" transform="rotate({rot} {x} {y})" '
            f'font-family="monospace" font-size="22" font-weight="700" fill="#0F172A" letter-spacing="2">{ch}</text>'
        )

    noise_lines = []
    for _ in range(3):
        y1 = 12 + secrets.randbelow(24)
        y2 = 12 + secrets.randbelow(24)
        noise_lines.append(
            f'<line x1="8" y1="{y1}" x2="216" y2="{y2}" stroke="#64748B" stroke-width="1.3" stroke-opacity="0.65" />'
        )

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 224 46" width="224" height="46">'
        '<rect width="224" height="46" rx="8" fill="#FEF3C7"/>'
        '<path d="M0 24 Q 56 12, 112 24 T 224 24" fill="none" stroke="#D97706" stroke-width="1.2" opacity="0.45"/>'
        f'{"".join(chars_svg)}{"".join(noise_lines)}</svg>'
    )
    return {"captcha_token": token, "captcha_svg": svg}


def verify_captcha_challenge(captcha_token: str, captcha_input: str) -> None:
    payload = verify_signed_payload(captcha_token or "")
    if payload.get("kind") != "captcha":
        raise ValueError("Invalid CAPTCHA challenge.")
    challenge_id = str(payload.get("jti") or "")
    if not challenge_id:
        raise ValueError("Invalid CAPTCHA challenge.")

    now = int(time.time())
    with _CAPTCHA_LOCK:
        _prune_expired_captchas(now)
        entry = _CAPTCHA_STORE.pop(challenge_id, None)

    if not entry:
        raise ValueError("CAPTCHA challenge expired or already used.")
    expected_code, exp = entry
    if exp < now:
        raise ValueError("CAPTCHA challenge has expired.")

    cap_clean = (captcha_input or "").strip().upper()
    if not cap_clean or not hmac.compare_digest(cap_clean, expected_code):
        raise ValueError("Security verification code (CAPTCHA) does not match.")


def create_session_token(role: str, operator_id: str) -> tuple[str, int]:
    now = int(time.time())
    exp = now + SESSION_TTL_SECONDS
    token = sign_payload({"kind": "session", "sub": operator_id, "role": role, "iat": now, "exp": exp})
    return token, exp


def verify_session_token(token: str) -> dict[str, Any]:
    payload = verify_signed_payload(token)
    if payload.get("kind") != "session":
        raise ValueError("Invalid session token type.")
    role = validate_role(str(payload.get("role", "")))
    return {
        "operator_id": str(payload.get("sub", "")),
        "role": role,
        "expires_at": int(payload.get("exp", 0)),
        "allowed_doc_types": list(RAG_DOC_TYPES_BY_ROLE[role]),
        "allowed_schema_relations": list(SCHEMA_RELATIONS_BY_ROLE[role]),
    }
