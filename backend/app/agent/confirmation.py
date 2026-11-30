"""Server-enforced confirmation gate and deterministic idempotency key generation."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from backend.app.schemas import PendingConfirmation, WRITE_TOOLS

_AFFIRMATIVE_PATTERN = re.compile(
    r"\b("
    r"haan|han|ha|haan\s*ji|ji\s*haan|yes|yeah|yep|yup|ok|okay|"
    r"theek\s*hai|thik\s*hai|sahi\s*hai|bilkul|kar\s*do|kardo|"
    r"likh\s*do|likhdo|mangwa\s*do|mangwado|bhej\s*do|confirm|done"
    r")\b",
    re.IGNORECASE,
)

_NEGATIVE_OR_CHANGE_PATTERN = re.compile(
    r"\b("
    r"nahi|nahin|na|mat|cancel|ruko|stop|rehne\s*do|galat|no|nope|"
    r"dont|don't|change|badlo|nahi\s*nahi"
    r")\b",
    re.IGNORECASE,
)


def make_idempotency_key(session_id: str, tool: str, args: dict[str, Any], turn_id: int) -> str:
    """Build a deterministic idempotency key from session_id + tool + canonical args + turn_id."""
    canonical = json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    raw = f"{session_id}|{tool}|{canonical}|{turn_id}".encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()[:8]
    safe_sid = re.sub(r"[^a-zA-Z0-9_-]", "", session_id)[:24] or "sess"
    return f"{safe_sid}-t{turn_id}-{digest}"


def format_confirmation_summary(tool: str, args: dict[str, Any]) -> str:
    if tool == "add_credit_entry":
        direction = "udhaar (credit)" if args["entry_type"] == "credit_given" else "jama (payment received)"
        note_part = f" [{args['note']}]" if args.get("note") else ""
        return f"{args['customer']}: Rs {args['amount']:g} {direction}{note_part}"
    if tool == "create_reorder":
        return f"Reorder {args['qty']} x {args['item']}"
    if tool == "create_order":
        return f"Create order {args.get('order_ref')}: {args.get('quantity')} x {args.get('item')} for {args.get('customer_name')}"
    if tool == "update_order_status":
        return f"Update order {args.get('order_ref')} status to {args.get('status')}"
    if tool == "delete_order":
        return f"Delete order {args.get('order_ref')}"
    if tool == "notify_delayed_supplier":
        return "Email suppliers about delayed orders"
    return f"{tool}: {args}"


def is_explicit_yes(utterance: str) -> bool:
    """Return True only when user text expresses affirmative consent without negation/change words."""
    text = utterance.strip()
    if not text:
        return False
    if _NEGATIVE_OR_CHANGE_PATTERN.search(text):
        return False
    return bool(_AFFIRMATIVE_PATTERN.search(text))


class ConfirmationGate:
    """Tracks pending write proposals and enforces server-side confirmation before execution."""

    def __init__(self, session_id: str, write_tools: frozenset[str] = WRITE_TOOLS) -> None:
        self.session_id = session_id
        self.write_tools = write_tools
        self.turn_id: int = 0
        self.pending: PendingConfirmation | None = None
        self.last_user_affirmative_turn: int | None = None
        self.last_user_utterance: str = ""

    def register_user_utterance(self, text: str) -> None:
        """Record a new user turn/utterance and check whether it affirms or rejects a pending write."""
        self.turn_id += 1
        self.last_user_utterance = text.strip()
        if self.pending is None:
            return
        if _NEGATIVE_OR_CHANGE_PATTERN.search(self.last_user_utterance):
            # User rejected or wants to change details -> revoke approval & drop stale proposal.
            self.last_user_affirmative_turn = None
            self.pending = None
        elif is_explicit_yes(self.last_user_utterance):
            self.last_user_affirmative_turn = self.turn_id

    def grant_ui_confirmation(self, confirmation_id: str) -> PendingConfirmation | None:
        """Grant explicit confirmation from the UI confirmation card."""
        if self.pending and self.pending.confirmation_id == confirmation_id:
            self.turn_id += 1
            self.last_user_affirmative_turn = self.turn_id
            return self.pending
        return None

    def cancel_pending(self, confirmation_id: str | None = None) -> bool:
        if self.pending is None:
            return False
        if confirmation_id and self.pending.confirmation_id != confirmation_id:
            return False
        self.pending = None
        self.last_user_affirmative_turn = None
        return True

    @staticmethod
    def _proposal_identity(tool: str, args: dict[str, Any]) -> tuple[Any, ...]:
        if tool == "add_credit_entry":
            return (
                tool,
                str(args.get("customer", "")).strip().lower(),
                round(float(args.get("amount", 0)), 2),
                str(args.get("entry_type", "")),
            )
        if tool == "create_reorder":
            return (
                tool,
                str(args.get("item", "")).strip().lower(),
                int(args.get("qty", 0)),
            )
        return (tool, json.dumps(args, sort_keys=True, separators=(",", ":")))

    def check_write(
        self, tool: str, validated_args: dict[str, Any]
    ) -> tuple[bool, str, PendingConfirmation | None]:
        """
        Validate whether a write tool call is confirmed in the current turn.

        Returns:
          (allowed, idempotency_key, pending_confirmation_if_blocked)
        """
        if tool not in self.write_tools:
            return True, make_idempotency_key(self.session_id, tool, validated_args, self.turn_id), None

        if self.pending is not None:
            same_proposal = self._proposal_identity(self.pending.tool, self.pending.args) == self._proposal_identity(
                tool, validated_args
            )
            if (
                same_proposal
                and self.last_user_affirmative_turn is not None
                and self.last_user_affirmative_turn > self.pending.turn_id
            ):
                # User explicitly confirmed in a subsequent turn and high-risk fields did not change.
                idem = self.pending.idempotency_key
                self.pending = None
                self.last_user_affirmative_turn = None
                return True, idem, None

        # Either first time seeing this write, or args changed mid-confirmation -> restart confirmation!
        idem = make_idempotency_key(self.session_id, tool, validated_args, self.turn_id)
        pending = PendingConfirmation(
            confirmation_id=idem,
            tool=tool,  # type: ignore[arg-type]
            args=validated_args,
            summary=format_confirmation_summary(tool, validated_args),
            idempotency_key=idem,
            turn_id=self.turn_id,
        )
        self.pending = pending
        self.last_user_affirmative_turn = None
        return False, idem, pending
