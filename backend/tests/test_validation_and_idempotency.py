"""Tests for tool arg validation, idempotency keys, confirmation gate, WS tokens, rate limit, and TTL cache."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from backend.app.agent.confirmation import ConfirmationGate, is_explicit_yes, make_idempotency_key
from backend.app.schemas import validate_tool_args
from backend.app.security import (
    ByteRateLimiter,
    SlidingWindowRateLimiter,
    create_ws_token,
    verify_ws_token,
)
from backend.app.services.cache import TTLReadCache


def test_validate_tool_args_accepts_and_normalizes():
    assert validate_tool_args("check_stock", {"item": "  cheeni  "}) == {"item": "cheeni"}
    assert validate_tool_args("get_customer_balance", {"customer": " Sharma ji "}) == {"customer": "Sharma ji"}
    assert validate_tool_args(
        "add_credit_entry",
        {"customer": "Sharma ji", "amount": 450.129, "entry_type": "credit_given", "note": " atta "},
    ) == {"customer": "Sharma ji", "amount": 450.13, "entry_type": "credit_given", "note": "atta"}
    assert validate_tool_args("create_reorder", {"item": "Sugar", "qty": 50}) == {"item": "Sugar", "qty": 50}


@pytest.mark.parametrize(
    "tool,args",
    [
        ("unknown_tool", {"item": "sugar"}),
        ("check_stock", {"item": "   "}),
        ("add_credit_entry", {"customer": "Sharma ji", "amount": 0, "entry_type": "credit_given"}),
        ("add_credit_entry", {"customer": "Sharma ji", "amount": 50001, "entry_type": "credit_given"}),
        ("add_credit_entry", {"customer": "Sharma ji", "amount": 100, "entry_type": "invalid_type"}),
        ("create_reorder", {"item": "Sugar", "qty": 0}),
        ("create_reorder", {"item": "Sugar", "qty": 1001}),
    ],
)
def test_validate_tool_args_rejects_invalid(tool: str, args: dict):
    with pytest.raises((ValidationError, ValueError)):
        validate_tool_args(tool, args)


def test_idempotency_key_is_deterministic_and_turn_sensitive():
    k1 = make_idempotency_key("sess123", "add_credit_entry", {"customer": "Sharma ji", "amount": 450}, 7)
    k2 = make_idempotency_key("sess123", "add_credit_entry", {"amount": 450, "customer": "Sharma ji"}, 7)
    k3 = make_idempotency_key("sess123", "add_credit_entry", {"customer": "Sharma ji", "amount": 450}, 8)
    assert k1 == k2
    assert k1 != k3


def test_confirmation_gate_enforces_explicit_next_turn_yes():
    gate = ConfirmationGate("sess-abc")
    gate.register_user_utterance("Sharma ji ke naam 450 udhaar likh do")

    # Even if user said "likh do" in initial request, first write call must be blocked for readback
    allowed, _, pending = gate.check_write(
        "add_credit_entry",
        {"customer": "Sharma ji", "amount": 450, "entry_type": "credit_given", "note": ""},
    )
    assert allowed is False
    assert pending is not None

    # Model calling again in the same turn without user yes must still be blocked
    allowed_same_turn, _, _ = gate.check_write(
        "add_credit_entry",
        {"customer": "Sharma ji", "amount": 450, "entry_type": "credit_given", "note": ""},
    )
    assert allowed_same_turn is False

    # User verbally confirms in next turn
    gate.register_user_utterance("Haan, theek hai kar do")
    allowed_after_yes, idem, pending_after = gate.check_write(
        "add_credit_entry",
        {"customer": "Sharma ji", "amount": 450, "entry_type": "credit_given", "note": ""},
    )
    assert allowed_after_yes is True
    assert idem == pending.idempotency_key
    assert pending_after is None


def test_is_explicit_yes_rejects_negations():
    assert is_explicit_yes("Haan kar do") is True
    assert is_explicit_yes("Theek hai") is True
    assert is_explicit_yes("Nahi, 500 kar do") is False
    assert is_explicit_yes("Cancel mat karo") is False


def test_ws_token_sign_verify_and_expiry():
    token, sid, exp = create_ws_token("my-secret", 60, session_id="sess-99")
    claims = verify_ws_token(token, "my-secret", now=exp - 10)
    assert claims["sid"] == "sess-99"

    with pytest.raises(ValueError, match="expired"):
        verify_ws_token(token, "my-secret", now=exp + 5)

    with pytest.raises(ValueError, match="signature"):
        verify_ws_token(token + "x", "my-secret", now=exp - 10)


def test_rate_limiter_enforces_limit():
    limiter = SlidingWindowRateLimiter(max_requests_per_minute=2, window_seconds=60.0)
    assert limiter.allow("u1", now=100.0) is True
    assert limiter.allow("u1", now=110.0) is True
    assert limiter.allow("u1", now=120.0) is False
    assert limiter.allow("u1", now=161.0) is True


@pytest.mark.asyncio
async def test_ttl_read_cache_hit_expire_and_invalidate():
    cache = TTLReadCache(default_ttl_seconds=10.0)
    await cache.set("check_stock:sugar", {"qty": 12}, now=100.0)
    assert await cache.get("check_stock:sugar", now=105.0) == {"qty": 12}
    assert cache.hits == 1
    assert await cache.get("check_stock:sugar", now=111.0) is None
    assert cache.misses == 1

    await cache.set("get_customer_balance:sharma", {"bal": 500}, now=120.0)
    removed = await cache.invalidate_prefix("get_customer_balance:")
    assert removed == 1
    assert await cache.get("get_customer_balance:sharma", now=121.0) is None


def test_byte_rate_limiter_allows_normal_audio_and_blocks_flood():
    limiter = ByteRateLimiter(max_bytes_per_second=64_000, window_seconds=1.0)
    # Normal 16kHz PCM stream: 32,000 B/s
    assert limiter.allow(32_000, now=10.0) is True
    assert limiter.allow(32_000, now=10.5) is True
    # Sudden flood exceeding 64,000 B/s inside the 1s window
    assert limiter.allow(10_000, now=10.8) is False
    # Recovers once window slides past 1.0s
    assert limiter.allow(32_000, now=11.6) is True
