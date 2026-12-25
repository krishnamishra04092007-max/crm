"""Password hashing (scrypt), session cookie signing, and login throttling."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
import time
from collections import defaultdict, deque

from .config import get_session_secret

COOKIE_NAME = "philco_session"
SESSION_TTL_SECONDS = 8 * 60 * 60
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32

THROTTLE_MAX_FAILURES = 5
THROTTLE_WINDOW_SECONDS = 15 * 60


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def validate_password_policy(password: str) -> str | None:
    if not isinstance(password, str):
        return "Password must be a string."
    if password == "12345678" or len(password) < 12:
        return "Password must be at least 12 characters."
    return None


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64e(salt)}${_b64e(digest)}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_s, hash_s = stored_hash.split("$", 5)
        if scheme != "scrypt":
            return False
        n, r, p = int(n_s), int(r_s), int(p_s)
        salt = _b64d(salt_s)
        expected = _b64d(hash_s)
        computed = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
        return hmac.compare_digest(computed, expected)
    except Exception:
        return False


DUMMY_PASSWORD_HASH = hash_password("philco-dummy-timing-guard-password")


def create_session_cookie(user_id: str, session_version: int, *, now: float | None = None) -> str:
    ts = int(now if now is not None else time.time())
    payload = {
        "user_id": str(user_id),
        "session_version": int(session_version),
        "exp": ts + SESSION_TTL_SECONDS,
    }
    encoded = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = hmac.new(get_session_secret(), encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded}.{sig}"


def decode_session_cookie(token: str, *, now: float | None = None) -> dict[str, object] | None:
    if not token or "." not in token:
        return None
    try:
        encoded, sig = token.split(".", 1)
        expected_sig = hmac.new(get_session_secret(), encoded.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        payload = json.loads(_b64d(encoded).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
        user_id = payload.get("user_id")
        sv = payload.get("session_version")
        exp = payload.get("exp")
        if not isinstance(user_id, str) or not isinstance(sv, int) or not isinstance(exp, (int, float)):
            return None
        ts = now if now is not None else time.time()
        if exp <= ts:
            return None
        return {"user_id": user_id, "session_version": sv, "exp": int(exp)}
    except Exception:
        return None


class LoginThrottle:
    """In-memory sliding-window throttle (5 failures per 15 minutes per email and per IP)."""

    def __init__(
        self,
        max_failures: int = THROTTLE_MAX_FAILURES,
        window_seconds: int = THROTTLE_WINDOW_SECONDS,
    ) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._by_key: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, dq: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def is_blocked(self, email: str, ip: str, *, now: float | None = None) -> bool:
        ts = now if now is not None else time.monotonic()
        with self._lock:
            for key in (f"email:{email.lower()}", f"ip:{ip}"):
                dq = self._by_key[key]
                self._prune(dq, ts)
                if len(dq) >= self.max_failures:
                    return True
        return False

    def record_failure(self, email: str, ip: str, *, now: float | None = None) -> None:
        ts = now if now is not None else time.monotonic()
        with self._lock:
            for key in (f"email:{email.lower()}", f"ip:{ip}"):
                dq = self._by_key[key]
                self._prune(dq, ts)
                dq.append(ts)

    def clear_email(self, email: str) -> None:
        with self._lock:
            self._by_key.pop(f"email:{email.lower()}", None)

    def reset(self) -> None:
        with self._lock:
            self._by_key.clear()


LOGIN_THROTTLE = LoginThrottle()
