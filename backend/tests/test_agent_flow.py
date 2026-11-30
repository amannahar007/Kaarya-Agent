"""Agent-logic tests with scripted Gemini tool calls: ambiguous name, missing amount, tool failure, mid-confirmation edit."""

from __future__ import annotations

import httpx
import pytest

from backend.app.agent.confirmation import ConfirmationGate
from backend.app.services.cache import TTLReadCache
from backend.app.services.gemini_live import ToolExecutor
from backend.app.services.n8n_client import N8NClient


@pytest.mark.asyncio
async def test_agent_ambiguous_name_missing_amount_and_tool_failure():
    def handler(request: httpx.Request) -> httpx.Response:
        import json

        payload = json.loads(request.read().decode("utf-8"))
        if payload["tool"] == "get_customer_balance":
            return httpx.Response(
                200,
                json={
                    "success": False,
                    "status": "ambiguous",
                    "message": "Multiple customers match.",
                    "data": {"candidates": ["Sharma ji", "Ramesh Sharma"]},
                    "duplicate": False,
                },
            )
        return httpx.Response(500, json={"error": {"code": "server_error", "message": "Sheet unavailable"}})

    events: list[dict] = []

    async def emit(ev: dict) -> None:
        events.append(ev)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    n8n = N8NClient("https://n8n.test/webhook/voice-tool", "sec", cache=TTLReadCache(0), http_client=http)
    executor = ToolExecutor(
        session_id="sess-agent-1",
        n8n_client=n8n,
        gate=ConfirmationGate("sess-agent-1"),
        emit_event=emit,
    )

    # 1. Ambiguous name
    ambig = await executor.execute_call("get_customer_balance", {"customer": "Sharma"})
    assert ambig["status"] == "ambiguous"
    assert ambig["data"]["candidates"] == ["Sharma ji", "Ramesh Sharma"]

    # 2. Missing amount rejected before hitting n8n
    missing_amt = await executor.execute_call(
        "add_credit_entry", {"customer": "Sharma ji", "entry_type": "credit_given"}
    )
    assert missing_amt["status"] == "error"
    assert "Invalid arguments" in missing_amt["message"]

    # 3. Tool failure (500) returns error cleanly
    failed = await executor.execute_call("check_stock", {"item": "Sugar"})
    assert failed["success"] is False
    assert failed["status"] == "error"
    await http.aclose()


@pytest.mark.asyncio
async def test_agent_user_changes_amount_mid_confirmation_restarts_gate():
    submitted_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        payload = json.loads(request.read().decode("utf-8"))
        submitted_payloads.append(payload)
        return httpx.Response(
            200,
            json={
                "success": True,
                "status": "ok",
                "message": f"Recorded Rs {payload['args']['amount']}",
                "data": {"entry_id": "L-1"},
                "duplicate": False,
            },
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    n8n = N8NClient("https://n8n.test/webhook/voice-tool", "sec", cache=TTLReadCache(0), http_client=http)
    gate = ConfirmationGate("sess-agent-2")
    executor = ToolExecutor(session_id="sess-agent-2", n8n_client=n8n, gate=gate)

    # Turn 1: user asks for 450 udhaar -> blocked for confirmation
    gate.register_user_utterance("Sharma ji ke naam 450 udhaar likh do")
    r1 = await executor.execute_call(
        "add_credit_entry",
        {"customer": "Sharma ji", "amount": 450, "entry_type": "credit_given", "note": "atta"},
    )
    assert r1["status"] == "confirmation_required"
    assert len(submitted_payloads) == 0

    # Turn 2: user changes amount mid-confirmation ("Nahi, 500 kar do")
    gate.register_user_utterance("Nahi, 500 kar do")
    r2 = await executor.execute_call(
        "add_credit_entry",
        {"customer": "Sharma ji", "amount": 500, "entry_type": "credit_given", "note": "atta"},
    )
    # Must restart confirmation for 500 rather than executing immediately!
    assert r2["status"] == "confirmation_required"
    assert "500" in r2["summary"]
    assert len(submitted_payloads) == 0

    # Turn 3: user confirms "Haan theek hai" -> now executes 500 once
    gate.register_user_utterance("Haan theek hai")
    r3 = await executor.execute_call(
        "add_credit_entry",
        {"customer": "Sharma ji", "amount": 500, "entry_type": "credit_given", "note": "atta"},
    )
    assert r3["success"] is True
    assert len(submitted_payloads) == 1
    assert submitted_payloads[0]["args"]["amount"] == 500.0
    assert submitted_payloads[0]["confirmed"] is True
    await http.aclose()


@pytest.mark.asyncio
async def test_agent_note_paraphrase_allowed_and_ui_confirm_writes_audit_sink():
    from collections import deque

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "success": True,
                "status": "ok",
                "message": "Reorder saved",
                "data": {"request_id": "R-1"},
                "duplicate": False,
            },
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cache = TTLReadCache(30.0)
    await cache.set("dashboard:snapshot", {"stale": True})
    n8n = N8NClient("https://n8n.test/webhook/voice-tool", "sec", cache=cache, http_client=http)
    gate = ConfirmationGate("sess-agent-3")
    audit_sink: deque[dict] = deque(maxlen=10)
    events: list[dict] = []

    async def emit(ev: dict) -> None:
        events.append(ev)

    executor = ToolExecutor(
        session_id="sess-agent-3",
        n8n_client=n8n,
        gate=gate,
        emit_event=emit,
        audit_sink=audit_sink,
        cache=cache,
    )

    # 1. Paraphrased note on credit entry should pass after explicit yes
    gate.register_user_utterance("Sharma ji ke naam 200 udhaar likh do")
    r_block = await executor.execute_call(
        "add_credit_entry",
        {"customer": "Sharma ji", "amount": 200, "entry_type": "credit_given", "note": "atta aur chini"},
    )
    assert r_block["status"] == "confirmation_required"
    gate.register_user_utterance("Haan")
    r_pass = await executor.execute_call(
        "add_credit_entry",
        {"customer": "sharma ji", "amount": 200, "entry_type": "credit_given", "note": "atta, chini"},
    )
    assert r_pass["success"] is True

    # 2. UI confirmation flow for create_reorder invalidates dashboard cache and appends audit_sink
    gate.register_user_utterance("Sugar 50 kg mangwa do")
    r_reorder_block = await executor.execute_call("create_reorder", {"item": "Sugar", "qty": 50})
    assert r_reorder_block["status"] == "confirmation_required"
    pending_ev = [e for e in events if e.get("type") == "confirm_pending"][-1]
    cid = pending_ev["pending"]["confirmation_id"]

    r_ui = await executor.execute_confirmed_from_ui(cid)
    assert r_ui is not None and r_ui["success"] is True
    assert len(audit_sink) == 2
    assert audit_sink[0]["tool"] == "create_reorder"
    assert await cache.get("dashboard:snapshot") is None
    assert any(e.get("type") == "confirm_cleared" for e in events)
    # Confirmation pauses must NOT inflate tool_calls_total (2 executed == 2/2)
    assert executor.metrics.tool_calls_total == 2
    assert executor.metrics.tool_calls_succeeded == 2
    await http.aclose()
