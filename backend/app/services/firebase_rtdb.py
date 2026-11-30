"""
Firebase Realtime Database REST client for Dukaan Voice.

Connects to FIREBASE_RTDB_URL (e.g. https://kaarya-agent-default-rtdb.firebaseio.com)
for indexed audit mirrors, low-stock snapshots, and real session telemetry.
Supports Google OAuth2 via service account JSON or legacy ?auth= DB secret.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger(__name__)


def _safe_key(raw: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", raw)[:120] or "unknown"


class FirebaseRTDBClient:
    """Async REST client for Firebase Realtime Database."""

    def __init__(
        self,
        base_url: str,
        service_account_path: str = "",
        db_secret: str = "",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.service_account_path = service_account_path.strip()
        self.db_secret = db_secret.strip()
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=5.0)
        self._credentials: Any = None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _get_auth_params_and_headers(self) -> tuple[dict[str, str], dict[str, str]]:
        params: dict[str, str] = {}
        headers: dict[str, str] = {}
        if self.db_secret:
            params["auth"] = self.db_secret
            return params, headers
        if self.service_account_path:
            try:
                from google.auth.transport.requests import Request
                from google.oauth2 import service_account

                if self._credentials is None:
                    self._credentials = service_account.Credentials.from_service_account_file(
                        self.service_account_path,
                        scopes=[
                            "https://www.googleapis.com/auth/userinfo.email",
                            "https://www.googleapis.com/auth/firebase.database",
                        ],
                    )
                if not self._credentials.valid:
                    self._credentials.refresh(Request())
                if self._credentials.token:
                    headers["Authorization"] = f"Bearer {self._credentials.token}"
            except Exception as exc:
                logger.warning("Firebase service account auth failed: %s", exc)
        return params, headers

    async def health_check(self) -> dict[str, Any]:
        if not self.base_url:
            return {"configured": False, "status": "unconfigured"}
        params, headers = self._get_auth_params_and_headers()
        params["shallow"] = "true"
        try:
            resp = await self._client.get(f"{self.base_url}/.json", params=params, headers=headers)
            if resp.status_code == 200:
                return {"configured": True, "status": "connected", "url": self.base_url}
            if resp.status_code in (401, 403):
                return {
                    "configured": True,
                    "status": "auth_required",
                    "url": self.base_url,
                    "http_status": resp.status_code,
                }
            return {
                "configured": True,
                "status": "error",
                "url": self.base_url,
                "http_status": resp.status_code,
            }
        except httpx.HTTPError as exc:
            return {"configured": True, "status": "unreachable", "error": str(exc)}

    async def record_audit_event(
        self,
        *,
        idempotency_key: str,
        session_id: str,
        tool: str,
        args: dict[str, Any],
        status: str,
        message: str,
        duplicate: bool = False,
    ) -> bool:
        if not self.base_url:
            return False
        key = _safe_key(idempotency_key)
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "idempotency_key": idempotency_key,
            "session_id": session_id,
            "tool": tool,
            "args": args,
            "status": status,
            "message": message,
            "duplicate": duplicate,
        }
        return await self._put(f"/dukaan_voice/audit_log/{key}.json", payload)

    async def record_session_metrics(self, session_id: str, metrics: dict[str, Any]) -> bool:
        if not self.base_url:
            return False
        key = _safe_key(session_id)
        payload = {**metrics, "updated_at": datetime.now(timezone.utc).isoformat()}
        return await self._put(f"/dukaan_voice/sessions/{key}.json", payload)

    async def update_low_stock_item(self, sku: str, item_data: dict[str, Any]) -> bool:
        if not self.base_url:
            return False
        key = _safe_key(sku or str(item_data.get("item", "unknown")))
        return await self._put(f"/dukaan_voice/low_stock/{key}.json", item_data)

    async def get_recent_actions(self, limit: int = 15) -> list[dict[str, Any]]:
        if not self.base_url:
            return []
        params, headers = self._get_auth_params_and_headers()
        try:
            resp = await self._client.get(
                f"{self.base_url}/dukaan_voice/audit_log.json",
                params=params,
                headers=headers,
            )
            if resp.status_code != 200:
                return []
            data = resp.json()
            if not isinstance(data, dict):
                return []
            items = list(data.values())
            items.sort(key=lambda x: str(x.get("timestamp", "")), reverse=True)
            return items[:limit]
        except Exception:
            return []

    async def _put(self, path: str, payload: dict[str, Any]) -> bool:
        params, headers = self._get_auth_params_and_headers()
        try:
            resp = await self._client.put(
                f"{self.base_url}{path}",
                params=params,
                headers=headers,
                json=payload,
            )
            return resp.status_code == 200
        except httpx.HTTPError as exc:
            logger.debug("Firebase RTDB write skipped (%s): %s", path, exc)
            return False
