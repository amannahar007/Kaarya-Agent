"""
Warehouse Orders ('Voice Agent - Action Router') tool schemas, declarations, and n8n adapter.

Matches the 7 intents in n8n workflow y7q3cA9yVHhk0keq:
  search_orders, get_order, create_order, update_order_status,
  delete_order, notify_delayed_supplier, generate_report
"""

from __future__ import annotations

import logging
from typing import Any, Literal

import httpx
from google.genai import types
from pydantic import BaseModel, Field, ValidationError, field_validator

from backend.app.schemas import N8NToolError, N8NToolResponse

logger = logging.getLogger(__name__)

OrderStatus = Literal["pending", "processing", "shipped", "delivered", "delayed", "cancelled"]

ORDERS_READ_TOOLS: frozenset[str] = frozenset({"search_orders", "get_order", "generate_report"})
ORDERS_WRITE_TOOLS: frozenset[str] = frozenset(
    {"create_order", "update_order_status", "delete_order", "notify_delayed_supplier"}
)
ORDERS_ALL_TOOLS: frozenset[str] = ORDERS_READ_TOOLS | ORDERS_WRITE_TOOLS


class SearchOrdersArgs(BaseModel):
    status: OrderStatus | None = None


class GetOrderArgs(BaseModel):
    order_ref: str = Field(min_length=1, max_length=64)

    @field_validator("order_ref")
    @classmethod
    def strip_ref(cls, v: str) -> str:
        c = v.strip()
        if not c:
            raise ValueError("order_ref must not be blank")
        return c


class CreateOrderArgs(BaseModel):
    order_ref: str = Field(min_length=1, max_length=64)
    customer_name: str = Field(min_length=1, max_length=120)
    item: str = Field(min_length=1, max_length=120)
    quantity: int = Field(ge=1, le=100000)
    supplier_id: str | None = Field(default=None, max_length=64)
    expected_date: str | None = Field(default=None, max_length=32)
    notes: str | None = Field(default=None, max_length=250)


class UpdateOrderStatusArgs(BaseModel):
    order_ref: str = Field(min_length=1, max_length=64)
    status: OrderStatus


class DeleteOrderArgs(BaseModel):
    order_ref: str = Field(min_length=1, max_length=64)


class EmptyArgs(BaseModel):
    pass


ORDERS_ARG_MODELS: dict[str, type[BaseModel]] = {
    "search_orders": SearchOrdersArgs,
    "get_order": GetOrderArgs,
    "create_order": CreateOrderArgs,
    "update_order_status": UpdateOrderStatusArgs,
    "delete_order": DeleteOrderArgs,
    "notify_delayed_supplier": EmptyArgs,
    "generate_report": EmptyArgs,
}


def validate_orders_args(tool: str, raw_args: dict[str, Any]) -> dict[str, Any]:
    cls = ORDERS_ARG_MODELS.get(tool)
    if cls is None:
        raise ValueError(f"Unknown orders tool: {tool}")
    return cls.model_validate(raw_args or {}).model_dump(exclude_none=True)


def build_orders_tool_declarations() -> list[types.Tool]:
    """Build the 7 Gemini FunctionDeclarations for Voice Agent - Action Router."""
    status_enum = ["pending", "processing", "shipped", "delivered", "delayed", "cancelled"]
    return [
        types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name="search_orders",
                    description="List orders, optionally filtered by status. Use for questions like 'show pending orders'. Never guess order data.",
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "status": types.Schema(type=types.Type.STRING, enum=status_enum),
                        },
                    ),
                ),
                types.FunctionDeclaration(
                    name="get_order",
                    description="Get one order by its reference, e.g. ORD-1001.",
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={"order_ref": types.Schema(type=types.Type.STRING)},
                        required=["order_ref"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="create_order",
                    description="Create a new order. Read details back and get a clear yes from the user before calling.",
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "order_ref": types.Schema(type=types.Type.STRING),
                            "customer_name": types.Schema(type=types.Type.STRING),
                            "item": types.Schema(type=types.Type.STRING),
                            "quantity": types.Schema(type=types.Type.INTEGER),
                            "supplier_id": types.Schema(type=types.Type.STRING),
                            "expected_date": types.Schema(type=types.Type.STRING, description="YYYY-MM-DD"),
                            "notes": types.Schema(type=types.Type.STRING),
                        },
                        required=["order_ref", "customer_name", "item", "quantity"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="update_order_status",
                    description="Change an order's status. Confirm with the user first.",
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "order_ref": types.Schema(type=types.Type.STRING),
                            "status": types.Schema(type=types.Type.STRING, enum=status_enum),
                        },
                        required=["order_ref", "status"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="delete_order",
                    description="Permanently delete an order. First call returns a confirmation request; only after the user says yes will the backend repeat the call with confirmation.",
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={"order_ref": types.Schema(type=types.Type.STRING)},
                        required=["order_ref"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="notify_delayed_supplier",
                    description="Email suppliers about delayed orders. First call returns a preview; emails are sent only after the user confirms.",
                    parameters=types.Schema(type=types.Type.OBJECT, properties={}),
                ),
                types.FunctionDeclaration(
                    name="generate_report",
                    description="Summary counts of orders by status and number delayed.",
                    parameters=types.Schema(type=types.Type.OBJECT, properties={}),
                ),
            ]
        )
    ]


class OrdersRouterClient:
    """
    HTTP client for n8n 'Voice Agent - Action Router' (workflow y7q3cA9yVHhk0keq).

    Enforces backend_rules:
    - Sends {session_id, user_id, intent, language, entities}
    - Sets entities.confirmed=true ONLY after user confirmation
    - Checks body.success and body.error_code even when HTTP is 200
    - Treats success=true with requires_confirmation=true as NOT DONE
    - Never auto-retries writes
    """

    def __init__(
        self,
        webhook_url: str,
        secret: str,
        timeout_seconds: float = 15.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.webhook_url = webhook_url.strip()
        self.secret = secret.strip()
        self.timeout_seconds = timeout_seconds
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=timeout_seconds)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def call_intent(
        self,
        *,
        intent: str,
        raw_entities: dict[str, Any],
        session_id: str,
        user_id: str = "voice-owner",
        language: str = "en",
        confirmed: bool = False,
    ) -> N8NToolResponse:
        try:
            entities = validate_orders_args(intent, raw_entities)
        except (ValidationError, ValueError) as exc:
            return N8NToolResponse(
                success=False,
                status="error",
                message=f"Invalid parameters for {intent}: {exc}",
                error=N8NToolError(code="INVALID_PARAMETERS", message=str(exc)),
            )

        if confirmed:
            entities["confirmed"] = True

        payload = {
            "session_id": session_id,
            "user_id": user_id,
            "intent": intent,
            "language": language,
            "entities": entities,
        }

        if not self.webhook_url:
            return N8NToolResponse(
                success=False,
                status="error",
                message="n8n webhook URL is not configured.",
                error=N8NToolError(code="N8N_UNCONFIGURED", message="N8N_WEBHOOK_URL is empty"),
            )

        is_read = intent in ORDERS_READ_TOOLS
        max_attempts = 2 if is_read else 1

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
                        message="Action Router returned non-JSON response.",
                        error=N8NToolError(code="MALFORMED_RESPONSE", message=resp.text[:200]),
                    )

                if resp.status_code != 200:
                    return N8NToolResponse(
                        success=False,
                        status="error",
                        message=str(body.get("message") or f"HTTP {resp.status_code}"),
                        error=N8NToolError(
                            code=str(body.get("error_code") or f"HTTP_{resp.status_code}"),
                            message=str(body.get("message") or resp.text[:200]),
                        ),
                    )

                return self._interpret_body(intent, body)

            except httpx.TimeoutException:
                if is_read and attempt + 1 < max_attempts:
                    continue
                return N8NToolResponse(
                    success=False,
                    status="error",
                    message="Action Router request timed out.",
                    error=N8NToolError(code="TIMEOUT", message="Timed out"),
                )
            except httpx.HTTPError as exc:
                if is_read and attempt + 1 < max_attempts:
                    continue
                return N8NToolResponse(
                    success=False,
                    status="error",
                    message=f"Action Router network error: {exc}",
                    error=N8NToolError(code="NETWORK_ERROR", message=str(exc)),
                )

        return N8NToolResponse(success=False, status="error", message="Request failed.")

    @staticmethod
    def _interpret_body(intent: str, body: dict[str, Any]) -> N8NToolResponse:
        # HTTP 200 can carry business errors; check body.success & body.error_code
        err_code = body.get("error_code")
        requires_confirm = bool(body.get("requires_confirmation"))
        verified = body.get("verified")
        raw_success = bool(body.get("success"))
        msg = str(body.get("message") or "")
        data = body.get("data") if isinstance(body.get("data"), dict) else None

        if err_code == "DUPLICATE_OPERATION":
            return N8NToolResponse(
                success=True,
                status="ok",
                message=msg or "Operation was already completed earlier (no duplicate created).",
                data=data,
                duplicate=True,
            )

        if err_code == "NOT_FOUND":
            return N8NToolResponse(
                success=False,
                status="not_found",
                message=msg or "Order not found.",
                data=data,
            )

        if requires_confirm:
            return N8NToolResponse(
                success=False,
                status="error",
                message=msg or f"Confirmation required before {intent}.",
                data={"requires_confirmation": True, **(data or {})},
                error=N8NToolError(code="CONFIRMATION_REQUIRED", message=msg or "Confirmation required"),
            )

        is_write = intent in ORDERS_WRITE_TOOLS
        if not raw_success or err_code or (is_write and verified is False):
            return N8NToolResponse(
                success=False,
                status="error",
                message=msg or f"Action failed ({err_code or 'unverified'}).",
                data=data,
                error=N8NToolError(code=str(err_code or "UNVERIFIED"), message=msg or "Action failed"),
            )

        return N8NToolResponse(
            success=True,
            status="ok",
            message=msg or f"{intent} completed.",
            data=data,
            duplicate=False,
        )
