"""
n8n Tool Gateway HTTP client.

Rules enforced here:
- Pydantic validation on every tool arg BEFORE calling n8n.
- 8-second request timeout.
- One automatic retry for READ tools only (never auto-retry writes).
- TTL read caching (invalidated on confirmed writes).
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from pydantic import ValidationError

from backend.app.schemas import (
    N8NToolError,
    N8NToolRequest,
    N8NToolResponse,
    READ_TOOLS,
    WRITE_TOOLS,
    validate_tool_args,
)
from backend.app.services.cache import TTLReadCache

logger = logging.getLogger(__name__)


class N8NClient:
    """Async client for the n8n Tool Gateway webhook."""

    def __init__(
        self,
        webhook_url: str,
        secret: str,
        timeout_seconds: float = 8.0,
        cache: TTLReadCache | None = None,
        http_client: httpx.AsyncClient | None = None,
        local_fallback_store: Any | None = None,
    ) -> None:
        self.webhook_url = webhook_url.strip()
        self.secret = secret.strip()
        self.timeout_seconds = timeout_seconds
        self.cache = cache or TTLReadCache()
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=timeout_seconds)
        self._local_fallback_store = local_fallback_store

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _cache_key(self, tool: str, args: dict[str, Any]) -> str:
        canonical = json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=True).lower()
        return f"{tool}:{canonical}"

    async def call_tool(
        self,
        *,
        tool: str,
        raw_args: dict[str, Any],
        session_id: str,
        idempotency_key: str | None = None,
        confirmed: bool = False,
    ) -> N8NToolResponse:
        # 1. Validate tool name and arguments strictly with Pydantic first
        try:
            validated_args = validate_tool_args(tool, raw_args)
        except (ValidationError, ValueError) as exc:
            return N8NToolResponse(
                success=False,
                status="error",
                message=f"Invalid tool arguments: {exc}",
                error=N8NToolError(code="invalid_args", message=str(exc)),
            )

        # 2. Enforce write preconditions locally as well
        if tool in WRITE_TOOLS:
            if not idempotency_key:
                return N8NToolResponse(
                    success=False,
                    status="error",
                    message="idempotency_key is required for write operations.",
                    error=N8NToolError(code="missing_idempotency_key", message="Missing idempotency_key"),
                )
            if not confirmed:
                return N8NToolResponse(
                    success=False,
                    status="error",
                    message="Confirmation required before executing write operation.",
                    error=N8NToolError(code="confirmation_required", message="User confirmation required"),
                )

        # 3. Serve reads from TTL cache when available
        is_read = tool in READ_TOOLS
        cache_key = self._cache_key(tool, validated_args)
        if is_read:
            cached = await self.cache.get(cache_key)
            if cached is not None:
                return cached

        # 4. Build typed request payload
        req_model = N8NToolRequest(
            tool=tool,  # type: ignore[arg-type]
            args=validated_args,
            idempotency_key=idempotency_key,
            confirmed=confirmed,
            session_id=session_id,
        )
        payload = req_model.model_dump(exclude_none=True)

        # Optional explicit local CSV fallback when N8N_WEBHOOK_URL is not yet configured
        if not self.webhook_url:
            if self._local_fallback_store is not None:
                status_code, raw_json = self._local_fallback_store.handle(self.secret or "dev-n8n-secret", payload)
                response = self._parse_response(status_code, raw_json)
                await self._handle_cache_after_call(tool, is_read, cache_key, response)
                return response
            return N8NToolResponse(
                success=False,
                status="error",
                message="n8n webhook URL is not configured on the server.",
                error=N8NToolError(code="n8n_unconfigured", message="N8N_WEBHOOK_URL is empty"),
            )

        # 5. Execute HTTP POST (1 retry for reads only; NEVER auto-retry writes)
        max_attempts = 2 if is_read else 1
        last_error: N8NToolResponse | None = None

        for attempt in range(max_attempts):
            try:
                resp = await self._client.post(
                    self.webhook_url,
                    json=payload,
                    headers={"X-API-Key": self.secret, "Content-Type": "application/json"},
                    timeout=self.timeout_seconds,
                )
                try:
                    body = resp.json()
                except ValueError:
                    return N8NToolResponse(
                        success=False,
                        status="error",
                        message="Tool gateway returned malformed JSON.",
                        error=N8NToolError(code="malformed_response", message=resp.text[:200]),
                    )
                if not isinstance(body, dict):
                    return N8NToolResponse(
                        success=False,
                        status="error",
                        message="Tool gateway returned unexpected payload shape.",
                        error=N8NToolError(code="malformed_response", message="Expected JSON object"),
                    )
                parsed = self._parse_response(resp.status_code, body)
                if resp.status_code >= 500 and is_read and attempt + 1 < max_attempts:
                    last_error = parsed
                    continue
                await self._handle_cache_after_call(tool, is_read, cache_key, parsed)
                return parsed

            except httpx.TimeoutException:
                last_error = N8NToolResponse(
                    success=False,
                    status="error",
                    message="Tool gateway timed out after 8 seconds.",
                    error=N8NToolError(code="timeout", message="Request timed out"),
                )
            except httpx.HTTPError as exc:
                last_error = N8NToolResponse(
                    success=False,
                    status="error",
                    message=f"Tool gateway network error: {exc}",
                    error=N8NToolError(code="network_error", message=str(exc)),
                )

            if not is_read:
                break

        assert last_error is not None
        return last_error

    async def _handle_cache_after_call(
        self, tool: str, is_read: bool, cache_key: str, response: N8NToolResponse
    ) -> None:
        if is_read and response.status in ("ok", "not_found", "ambiguous"):
            await self.cache.set(cache_key, response)
        elif tool == "add_credit_entry" and response.success:
            await self.cache.invalidate_prefix("get_customer_balance:")
        elif tool == "create_reorder" and response.success:
            await self.cache.invalidate_prefix("check_stock:")

    @staticmethod
    def _parse_response(status_code: int, body: dict[str, Any]) -> N8NToolResponse:
        if status_code == 200:
            try:
                return N8NToolResponse.model_validate(body)
            except ValidationError as exc:
                return N8NToolResponse(
                    success=False,
                    status="error",
                    message="Tool gateway response did not match schema.",
                    error=N8NToolError(code="malformed_response", message=str(exc)),
                )
        err = body.get("error") if isinstance(body.get("error"), dict) else {}
        code = str(err.get("code") or f"http_{status_code}")
        msg = str(err.get("message") or body.get("message") or f"HTTP {status_code}")
        return N8NToolResponse(
            success=False,
            status="error",
            message=msg,
            error=N8NToolError(code=code, message=msg),
        )
