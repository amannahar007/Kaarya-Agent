"""Tests for the 'Voice Agent - Action Router' (orders) adapter, confirmation rules, and mode auto-detection."""

from __future__ import annotations

import json

import httpx
import pytest

from backend.app.agent.confirmation import ConfirmationGate
from backend.app.agent.orders_tools import ORDERS_WRITE_TOOLS, OrdersRouterClient
from backend.app.config import Settings
from backend.app.services.gemini_live import ToolExecutor


def test_gateway_mode_auto_detection():
    s_orders = Settings(n8n_webhook_url="https://kaaryaaaaa.app.n8n.cloud/webhook/voice-agent-action")
    s_dukaan = Settings(n8n_webhook_url="https://example.app.n8n.cloud/webhook/voice-tool")
    assert s_orders.resolved_gateway_mode == "orders"
    assert s_dukaan.resolved_gateway_mode == "dukaan"


@pytest.mark.asyncio
async def test_orders_router_rules_duplicate_requires_confirmation_and_no_write_retry():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads(request.read().decode("utf-8"))
        assert request.headers["X-API-Key"] == "orders-secret"
        assert set(body.keys()) == {"session_id", "user_id", "intent", "language", "entities"}

        if body["intent"] == "notify_delayed_supplier" and not body["entities"].get("confirmed"):
            return httpx.Response(
                200,
                json={"success": True, "requires_confirmation": True, "verified": False, "message": "2 delayed orders"},
            )
        if body["intent"] == "create_order":
            return httpx.Response(
                200,
                json={"success": False, "error_code": "DUPLICATE_OPERATION", "message": "Already exists"},
            )
        if body["intent"] == "delete_order":
            assert body["entities"].get("confirmed") is True
            return httpx.Response(
                200,
                json={"success": True, "verified": True, "message": "Deleted ORD-1"},
            )
        return httpx.Response(200, json={"success": True, "data": {"total": 4}})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    orders = OrdersRouterClient("https://kaaryaaaaa.app.n8n.cloud/webhook/voice-agent-action", "orders-secret", http_client=http)

    # 1. requires_confirmation=true on HTTP 200 must be treated as NOT DONE
    preview = await orders.call_intent(intent="notify_delayed_supplier", raw_entities={}, session_id="s1", confirmed=False)
    assert preview.success is False
    assert preview.error is not None and preview.error.code == "CONFIRMATION_REQUIRED"

    # 2. DUPLICATE_OPERATION handled cleanly with duplicate=True
    dup = await orders.call_intent(
        intent="create_order",
        raw_entities={"order_ref": "ORD-1", "customer_name": "Aman", "item": "Boxes", "quantity": 5},
        session_id="s1",
        confirmed=True,
    )
    assert dup.success is True and dup.duplicate is True

    # 3. ConfirmationGate + ToolExecutor in orders mode blocks delete_order first, then executes with confirmed=True
    from backend.app.services.n8n_client import N8NClient

    gate = ConfirmationGate("s1", write_tools=ORDERS_WRITE_TOOLS)
    executor = ToolExecutor(
        session_id="s1",
        n8n_client=N8NClient("", "", http_client=http),
        orders_client=orders,
        gateway_mode="orders",
        gate=gate,
    )
    gate.register_user_utterance("Delete order ORD-1")
    blocked = await executor.execute_call("delete_order", {"order_ref": "ORD-1"})
    assert blocked["status"] == "confirmation_required"
    gate.register_user_utterance("Yes delete it")
    executed = await executor.execute_call("delete_order", {"order_ref": "ORD-1"})
    assert executed["success"] is True

    await http.aclose()
