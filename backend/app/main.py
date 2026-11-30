"""FastAPI application entrypoint for Dukaan Voice."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from backend.app.agent.orders_tools import OrdersRouterClient
from backend.app.config import Settings, get_settings
from backend.app.schemas import SessionTokenResponse
from backend.app.security import (
    ByteRateLimiter,
    SlidingWindowRateLimiter,
    create_ws_token,
    verify_ws_token,
)
from backend.app.services.cache import TTLReadCache
from backend.app.services.firebase_rtdb import FirebaseRTDBClient
from backend.app.services.gemini_live import GeminiLiveBridge
from backend.app.services.n8n_client import N8NClient

logger = logging.getLogger(__name__)


def _maybe_load_local_fallback(settings: Settings) -> Any | None:
    if settings.n8n_webhook_url.strip() or not settings.use_local_csv_gateway:
        return None
    try:
        import sys

        scripts_dir = Path(__file__).resolve().parent.parent.parent / "scripts"
        if str(scripts_dir) not in sys.path:
            sys.path.insert(0, str(scripts_dir))
        from mock_n8n_gateway import InMemorySheetStore  # type: ignore[import-not-found]

        logger.warning("USE_LOCAL_CSV_GATEWAY=true: using offline CSV gateway fallback (dev only).")
        return InMemorySheetStore(settings.n8n_secret or "dev-n8n-secret")
    except Exception as exc:
        logger.warning("Could not load local CSV gateway fallback: %s", exc)
        return None


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        cache = TTLReadCache(default_ttl_seconds=cfg.read_cache_ttl_seconds)
        fallback = _maybe_load_local_fallback(cfg)
        n8n = N8NClient(
            webhook_url=cfg.n8n_webhook_url,
            secret=cfg.n8n_secret,
            timeout_seconds=cfg.n8n_timeout_seconds,
            cache=cache,
            local_fallback_store=fallback,
        )
        orders_client = OrdersRouterClient(
            webhook_url=cfg.n8n_webhook_url,
            secret=cfg.n8n_secret,
            timeout_seconds=max(cfg.n8n_timeout_seconds, 15.0),
        )
        firebase = FirebaseRTDBClient(
            base_url=cfg.firebase_rtdb_url,
            service_account_path=cfg.firebase_service_account_path,
            db_secret=cfg.firebase_db_secret,
        )
        limiter = SlidingWindowRateLimiter(max_requests_per_minute=cfg.rate_limit_requests_per_minute)
        app.state.settings = cfg
        app.state.cache = cache
        app.state.n8n = n8n
        app.state.orders = orders_client
        app.state.firebase = firebase
        app.state.rate_limiter = limiter
        app.state.audit_log = deque(maxlen=50)
        app.state.dashboard_lock = asyncio.Lock()
        app.state.audit_lock = asyncio.Lock()
        try:
            yield
        finally:
            await n8n.aclose()
            await orders_client.aclose()
            await firebase.aclose()

    app = FastAPI(title="Dukaan Voice API", version="0.2.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.get("/health")
    async def health() -> dict[str, Any]:
        fb_status = await app.state.firebase.health_check()
        cache: TTLReadCache = app.state.cache
        return {
            "ok": True,
            "gemini_configured": bool(cfg.gemini_api_key.strip()),
            "gemini_model": cfg.gemini_live_model,
            "gateway_mode": cfg.resolved_gateway_mode,
            "n8n_configured": bool(cfg.n8n_webhook_url.strip()),
            "local_csv_fallback": bool(cfg.use_local_csv_gateway and not cfg.n8n_webhook_url.strip()),
            "firebase": fb_status,
            "cache": {"hits": cache.hits, "misses": cache.misses, "ttl_seconds": cache.default_ttl},
        }

    @app.post("/api/session/token", response_model=SessionTokenResponse)
    async def issue_session_token(request: Request) -> SessionTokenResponse:
        client_ip = request.client.host if request.client else "unknown"
        if not app.state.rate_limiter.allow(f"token:{client_ip}"):
            raise HTTPException(status_code=429, detail="Too many session token requests. Please wait.")
        token, sid, exp = create_ws_token(cfg.ws_auth_secret, cfg.ws_token_ttl_seconds)
        return SessionTokenResponse(
            token=token,
            session_id=sid,
            expires_at=exp,
            max_session_seconds=cfg.max_session_seconds,
        )

    @app.get("/api/dashboard")
    async def dashboard_snapshot() -> dict[str, Any]:
        cache: TTLReadCache = app.state.cache
        cached = await cache.get("dashboard:snapshot")
        if cached is not None:
            return cached

        async with app.state.dashboard_lock:
            cached = await cache.get("dashboard:snapshot")
            if cached is not None:
                return cached

            fb_actions = await app.state.firebase.get_recent_actions(limit=15)
            merged_actions: list[dict[str, Any]] = []
            seen_keys: set[str] = set()
            for entry in list(app.state.audit_log) + list(fb_actions):
                idem_key = str(entry.get("idempotency_key") or "")
                if idem_key and idem_key in seen_keys:
                    continue
                if idem_key:
                    seen_keys.add(idem_key)
                merged_actions.append(entry)
            merged_actions.sort(key=lambda x: str(x.get("timestamp", "")), reverse=True)
            recent_actions = merged_actions[:15]

            low_stock_items: list[dict[str, Any]] = []
            seen_skus: set[str] = set()
            if cfg.resolved_gateway_mode == "dukaan":
                for probe_item in ("cheeni", "dal", "chai patti", "atta", "chawal", "tel"):
                    res = await app.state.n8n.call_tool(
                        tool="check_stock",
                        raw_args={"item": probe_item},
                        session_id="dashboard-poll",
                    )
                    if res.status == "ok" and res.data and res.data.get("low_stock"):
                        sku = str(res.data.get("sku") or res.data.get("item") or "")
                        if sku not in seen_skus:
                            seen_skus.add(sku)
                            low_stock_items.append(res.data)

            snapshot = {"low_stock": low_stock_items, "recent_actions": recent_actions}
            await cache.set("dashboard:snapshot", snapshot)
            return snapshot

    @app.get("/api/audit")
    async def audit_feed(limit: int = Query(default=20, ge=1, le=50)) -> dict[str, Any]:
        cache: TTLReadCache = app.state.cache
        cache_key = f"audit:recent:{limit}"
        cached = await cache.get(cache_key)
        if cached is not None:
            return cached

        async with app.state.audit_lock:
            cached = await cache.get(cache_key)
            if cached is not None:
                return cached

            fb_actions = await app.state.firebase.get_recent_actions(limit=limit)
            merged: list[dict[str, Any]] = []
            seen: set[str] = set()
            for entry in list(app.state.audit_log) + list(fb_actions):
                idem_key = str(entry.get("idempotency_key") or "")
                if idem_key and idem_key in seen:
                    continue
                if idem_key:
                    seen.add(idem_key)
                merged.append(entry)
            merged.sort(key=lambda x: str(x.get("timestamp", "")), reverse=True)
            result = {"items": merged[:limit]}
            await cache.set(cache_key, result, ttl_seconds=min(5.0, cache.default_ttl or 5.0))
            return result

    @app.websocket("/ws/voice")
    async def voice_ws(websocket: WebSocket, token: str = Query(default="")) -> None:
        try:
            claims = verify_ws_token(token, cfg.ws_auth_secret)
        except ValueError as exc:
            await websocket.close(code=4401, reason=str(exc))
            return

        session_id = str(claims["sid"])
        if not cfg.gemini_api_key.strip():
            await websocket.close(code=4500, reason="GEMINI_API_KEY is not configured")
            return

        await websocket.accept()
        limiter: SlidingWindowRateLimiter = app.state.rate_limiter
        audio_limiter = ByteRateLimiter(max_bytes_per_second=96_000)
        ws_send_lock = asyncio.Lock()

        async def emit_event(event: dict[str, Any]) -> None:
            async with ws_send_lock:
                await websocket.send_text(json.dumps(event, separators=(",", ":")))

        async def emit_audio(pcm_bytes: bytes) -> None:
            async with ws_send_lock:
                await websocket.send_bytes(pcm_bytes)

        bridge = GeminiLiveBridge(
            settings=cfg,
            session_id=session_id,
            n8n_client=app.state.n8n,
            orders_client=app.state.orders,
            firebase=app.state.firebase,
            emit_event=emit_event,
            emit_audio=emit_audio,
            audit_sink=app.state.audit_log,
            cache=app.state.cache,
        )

        bridge_task = asyncio.create_task(bridge.run(), name=f"gemini-live-{session_id}")
        started_at = time.monotonic()

        try:
            while True:
                if time.monotonic() - started_at > cfg.max_session_seconds:
                    await emit_event(
                        {
                            "type": "error",
                            "code": "session_expired",
                            "message": "Maximum session duration reached. Reconnect to continue.",
                        }
                    )
                    break

                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    break

                if "bytes" in message and message["bytes"] is not None:
                    chunk = message["bytes"]
                    if not audio_limiter.allow(len(chunk)):
                        continue
                    await bridge.send_pcm_audio(chunk)
                    continue

                if "text" in message and message["text"] is not None:
                    if not limiter.allow(f"ws:{session_id}"):
                        await emit_event(
                            {
                                "type": "error",
                                "code": "rate_limited",
                                "message": "Too many requests in this session. Slow down slightly.",
                            }
                        )
                        continue
                    try:
                        payload = json.loads(message["text"])
                    except json.JSONDecodeError:
                        continue

                    msg_type = payload.get("type")
                    if msg_type == "text" and isinstance(payload.get("text"), str):
                        await bridge.send_user_text(payload["text"])
                    elif msg_type == "confirm_action" and isinstance(payload.get("confirmation_id"), str):
                        await bridge.confirm_from_ui(payload["confirmation_id"])
                    elif msg_type == "cancel_action":
                        await bridge.cancel_from_ui(payload.get("confirmation_id"))
                    elif msg_type == "ping":
                        await emit_event({"type": "pong", "ts": time.time()})

        except WebSocketDisconnect:
            pass
        except Exception as exc:
            logger.exception("WebSocket voice session error (%s): %s", session_id, exc)
        finally:
            await bridge.close()
            bridge_task.cancel()
            try:
                await bridge_task
            except asyncio.CancelledError:
                pass

    return app


app = create_app()
