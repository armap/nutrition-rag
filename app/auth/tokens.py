"""HMAC-SHA256 signed Bearer tokens (no external JWT dependency)."""

import base64
import hashlib
import hmac
import json
import secrets
import time


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    if not value or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for c in value):
        raise ValueError("Invalid base64url")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _sign(payload_b64: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return _b64encode(digest)


def create_token(user_id: str, *, secret: str, ttl_seconds: int, now: int | None = None) -> tuple[str, int]:
    """Create a signed token; return ``(token, exp_unix_ts)``.

    Callers persist ``sha256(token.hexdigest()...)`` in ``sessions.token_hash``.
    """
    issued_at = int(time.time()) if now is None else now
    expires_at = issued_at + ttl_seconds
    # jti ensures repeated logins in the same second produce distinct session tokens.
    payload = {"sub": user_id, "iat": issued_at, "exp": expires_at, "jti": secrets.token_hex(8)}
    payload_b64 = _b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = _sign(payload_b64, secret)
    return f"{payload_b64}.{signature}", expires_at


def verify_token(token: str, *, secret: str, now: int | None = None) -> str | None:
    """Return the user id for a valid, unexpired token, else ``None``."""
    try:
        payload_b64, signature = token.split(".")
        if not payload_b64 or not signature:
            return None
        expected = _sign(payload_b64, secret)
        if not hmac.compare_digest(signature, expected):
            return None
        payload = json.loads(_b64decode(payload_b64))
        if not isinstance(payload, dict):
            return None
        sub = payload.get("sub")
        exp = payload.get("exp")
        iat = payload.get("iat")
        if not isinstance(sub, str) or not sub:
            return None
        if not isinstance(exp, int) or isinstance(exp, bool):
            return None
        if not isinstance(iat, int) or isinstance(iat, bool):
            return None
        current = int(time.time()) if now is None else now
        if current >= exp:
            return None
        return sub
    except (AttributeError, ValueError, TypeError, UnicodeError):
        return None


def hash_token(token: str) -> str:
    """SHA-256 hex digest of an issued bearer token for session persistence."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
