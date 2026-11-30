"""Tests for FastAPI /health, /api/session/token, rate limiting, and WebSocket auth."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from backend.app.config import Settings
from backend.app.main import create_app


def _test_settings() -> Settings:
    return Settings(
        gemini_api_key="test-key-only",
        n8n_webhook_url="",
        use_local_csv_gateway=True,
        firebase_rtdb_url="",
        ws_auth_secret="test-ws-secret",
        rate_limit_requests_per_minute=2,
    )


def test_health_and_token_rate_limit():
    app = create_app(_test_settings())
    with TestClient(app) as client:
        h = client.get("/health")
        assert h.status_code == 200
        body = h.json()
        assert body["ok"] is True
        assert body["gemini_configured"] is True
        assert body["local_csv_fallback"] is True

        t1 = client.post("/api/session/token")
        t2 = client.post("/api/session/token")
        t3 = client.post("/api/session/token")
        assert t1.status_code == 200 and "token" in t1.json()
        assert t2.status_code == 200
        assert t3.status_code == 429


def test_websocket_rejects_invalid_token():
    app = create_app(_test_settings())
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws/voice?token=invalid.token"):
                pass
        assert exc_info.value.code == 4401


def test_dashboard_returns_low_stock_and_runtime_audit_log():
    app = create_app(_test_settings())
    with TestClient(app) as client:
        app.state.audit_log.appendleft(
            {
                "timestamp": "2026-11-30T00:00:00+00:00",
                "idempotency_key": "sess1-t1-abc",
                "session_id": "sess1",
                "tool": "check_stock",
                "args": {"item": "cheeni"},
                "status": "ok",
                "message": "Sugar: 12 kg in stock (low).",
                "duplicate": False,
            }
        )
        res = client.get("/api/dashboard")
        assert res.status_code == 200
        data = res.json()
        low_items = {item["item"] for item in data["low_stock"]}
        assert {"Sugar", "Toor Dal", "Tea Powder"}.issubset(low_items)
        assert len(data["recent_actions"]) >= 1
        assert data["recent_actions"][0]["idempotency_key"] == "sess1-t1-abc"

        audit_res = client.get("/api/audit?limit=10")
        assert audit_res.status_code == 200
        audit_items = audit_res.json()["items"]
        assert len(audit_items) == 1
        assert audit_items[0]["tool"] == "check_stock"
