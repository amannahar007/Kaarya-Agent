"""Tests for N8NClient with mock HTTP transport (success, 401, 409, timeout, malformed, retry policy)."""

from __future__ import annotations

import httpx
import pytest

from backend.app.services.cache import TTLReadCache
from backend.app.services.n8n_client import N8NClient


@pytest.mark.asyncio
async def test_n8n_read_success_and_ttl_cache():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.headers["X-API-Key"] == "secret-1"
        return httpx.Response(
            200,
            json={
                "success": True,
                "status": "ok",
                "message": "Sugar: 12 kg in stock (low).",
                "data": {"item": "Sugar", "qty": 12, "low_stock": True},
                "duplicate": False,
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    n8n = N8NClient("https://n8n.test/webhook/voice-tool", "secret-1", cache=TTLReadCache(15.0), http_client=client)

    r1 = await n8n.call_tool(tool="check_stock", raw_args={"item": "cheeni"}, session_id="s1")
    r2 = await n8n.call_tool(tool="check_stock", raw_args={"item": "cheeni"}, session_id="s1")
    assert r1.success is True and r1.data["item"] == "Sugar"
    assert r2.data["item"] == "Sugar"
    assert calls == 1  # second call served from TTL cache
    await client.aclose()


@pytest.mark.asyncio
async def test_n8n_read_retries_once_on_timeout_write_never_retries():
    read_attempts = 0
    write_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal read_attempts, write_attempts
        body = request.read().decode("utf-8")
        if '"check_stock"' in body:
            read_attempts += 1
            if read_attempts == 1:
                raise httpx.ReadTimeout("timed out")
            return httpx.Response(200, json={"success": True, "status": "ok", "message": "ok", "duplicate": False})
        write_attempts += 1
        raise httpx.ReadTimeout("write timed out")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    n8n = N8NClient("https://n8n.test/webhook/voice-tool", "secret-1", cache=TTLReadCache(0), http_client=client)

    read_res = await n8n.call_tool(tool="check_stock", raw_args={"item": "sugar"}, session_id="s1")
    assert read_res.success is True
    assert read_attempts == 2

    write_res = await n8n.call_tool(
        tool="create_reorder",
        raw_args={"item": "Sugar", "qty": 50},
        session_id="s1",
        idempotency_key="s1-t1-abc",
        confirmed=True,
    )
    assert write_res.success is False
    assert write_res.error is not None and write_res.error.code == "timeout"
    assert write_attempts == 1  # NEVER auto-retried
    await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_code,body,expected_code",
    [
        (401, {"success": False, "status": "error", "error": {"code": "unauthorized", "message": "Bad key"}}, "unauthorized"),
        (409, {"success": False, "status": "error", "error": {"code": "confirmation_required", "message": "Confirm first"}}, "confirmation_required"),
    ],
)
async def test_n8n_error_codes(status_code: int, body: dict, expected_code: str):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=body)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    n8n = N8NClient("https://n8n.test/webhook/voice-tool", "secret-1", http_client=client)
    res = await n8n.call_tool(
        tool="create_reorder",
        raw_args={"item": "Sugar", "qty": 10},
        session_id="s1",
        idempotency_key="k1",
        confirmed=True,
    )
    assert res.success is False
    assert res.error is not None and res.error.code == expected_code
    await client.aclose()


@pytest.mark.asyncio
async def test_n8n_malformed_json_response():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>Bad Gateway</html>")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    n8n = N8NClient("https://n8n.test/webhook/voice-tool", "secret-1", http_client=client)
    res = await n8n.call_tool(tool="check_stock", raw_args={"item": "sugar"}, session_id="s1")
    assert res.success is False
    assert res.error is not None and res.error.code == "malformed_response"
    await client.aclose()
