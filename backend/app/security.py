"""Short-lived HMAC WebSocket tokens and per-session rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def create_ws_token(secret: str, ttl_seconds: int, session_id: str | None = None) -> tuple[str, str, int]:
    """Mint a short-lived HMAC-SHA256 signed WebSocket session token."""
    sid = session_id or f"sess-{secrets.token_hex(6)}"
    exp = int(time.time()) + max(30, ttl_seconds)
    payload = {"sid": sid, "exp": exp, "nonce": secrets.token_hex(6)}
    body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64url_encode(hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}", sid, exp


def verify_ws_token(token: str, secret: str, now: float | None = None) -> dict[str, object]:
    """Verify HMAC signature and expiry. Raises ValueError on invalid or expired token."""
    if not token or "." not in token:
        raise ValueError("Malformed token")
    body, sig = token.split(".", 1)
    expected_sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig, expected_sig):
        raise ValueError("Invalid token signature")
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Invalid token payload") from exc
    current = now if now is not None else time.time()
    if int(payload.get("exp", 0)) < current:
        raise ValueError("Token expired")
    if not payload.get("sid"):
        raise ValueError("Missing session id")
    return payload


class SlidingWindowRateLimiter:
    """In-memory per-key sliding-window rate limiter (60s window)."""

    def __init__(self, max_requests_per_minute: int = 60, window_seconds: float = 60.0) -> None:
        self.max_requests = max(1, max_requests_per_minute)
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, now: float | None = None) -> bool:
        ts = now if now is not None else time.monotonic()
        cutoff = ts - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(ts)
        return True

    def remaining(self, key: str, now: float | None = None) -> int:
        ts = now if now is not None else time.monotonic()
        cutoff = ts - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return max(0, self.max_requests - len(bucket))


class ByteRateLimiter:
    """Sliding 1-second byte-rate limiter to protect WebSocket audio ingress under load."""

    def __init__(self, max_bytes_per_second: int = 96_000, window_seconds: float = 1.0) -> None:
        self.max_bytes = max(1024, max_bytes_per_second)
        self.window_seconds = window_seconds
        self._chunks: deque[tuple[float, int]] = deque()
        self._total = 0

    def allow(self, num_bytes: int, now: float | None = None) -> bool:
        ts = now if now is not None else time.monotonic()
        cutoff = ts - self.window_seconds
        while self._chunks and self._chunks[0][0] <= cutoff:
            _, old_len = self._chunks.popleft()
            self._total -= old_len
        if self._total + num_bytes > self.max_bytes:
            return False
        self._chunks.append((ts, num_bytes))
        self._total += num_bytes
        return True
