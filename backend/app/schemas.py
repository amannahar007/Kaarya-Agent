"""Pydantic schemas for tool validation, n8n contracts, and WebSocket events."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

ToolName = Literal[
    "check_stock",
    "get_customer_balance",
    "add_credit_entry",
    "create_reorder",
]

WRITE_TOOLS: frozenset[str] = frozenset({"add_credit_entry", "create_reorder"})
READ_TOOLS: frozenset[str] = frozenset({"check_stock", "get_customer_balance"})


class CheckStockArgs(BaseModel):
    item: str = Field(min_length=1, max_length=80)

    @field_validator("item")
    @classmethod
    def strip_item(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("item must not be blank")
        return cleaned


class GetCustomerBalanceArgs(BaseModel):
    customer: str = Field(min_length=1, max_length=80)

    @field_validator("customer")
    @classmethod
    def strip_customer(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("customer must not be blank")
        return cleaned


class AddCreditEntryArgs(BaseModel):
    customer: str = Field(min_length=1, max_length=80)
    amount: float = Field(gt=0, le=50000)
    entry_type: Literal["credit_given", "payment_received"]
    note: str = Field(default="", max_length=200)

    @field_validator("customer")
    @classmethod
    def strip_customer(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("customer must not be blank")
        return cleaned

    @field_validator("amount")
    @classmethod
    def round_amount(cls, v: float) -> float:
        return round(float(v), 2)

    @field_validator("note")
    @classmethod
    def trim_note(cls, v: str) -> str:
        return v.strip()[:200]


class CreateReorderArgs(BaseModel):
    item: str = Field(min_length=1, max_length=80)
    qty: int = Field(ge=1, le=1000)

    @field_validator("item")
    @classmethod
    def strip_item(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("item must not be blank")
        return cleaned


TOOL_ARG_MODELS: dict[str, type[BaseModel]] = {
    "check_stock": CheckStockArgs,
    "get_customer_balance": GetCustomerBalanceArgs,
    "add_credit_entry": AddCreditEntryArgs,
    "create_reorder": CreateReorderArgs,
}


def validate_tool_args(tool: str, raw_args: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize tool arguments using Pydantic before calling n8n."""
    model_cls = TOOL_ARG_MODELS.get(tool)
    if model_cls is None:
        raise ValueError(f"Unknown tool: {tool}")
    validated = model_cls.model_validate(raw_args)
    return validated.model_dump()


class N8NToolRequest(BaseModel):
    tool: ToolName
    args: dict[str, Any]
    idempotency_key: str | None = Field(default=None, max_length=120)
    confirmed: bool = False
    session_id: str = Field(min_length=1, max_length=80)


class N8NToolError(BaseModel):
    code: str
    message: str


class N8NToolResponse(BaseModel):
    success: bool
    status: Literal["ok", "not_found", "ambiguous", "error"]
    message: str
    data: dict[str, Any] | None = None
    duplicate: bool = False
    error: N8NToolError | None = None


class PendingConfirmation(BaseModel):
    confirmation_id: str
    tool: Literal["add_credit_entry", "create_reorder"]
    args: dict[str, Any]
    summary: str
    idempotency_key: str
    turn_id: int


class SessionTokenResponse(BaseModel):
    token: str
    session_id: str
    expires_at: int
    max_session_seconds: int


class SessionMetrics(BaseModel):
    session_id: str
    time_to_first_audio_ms: float | None = None
    tool_calls_total: int = 0
    tool_calls_succeeded: int = 0
    interruptions_handled: int = 0
    reconnects: int = 0
