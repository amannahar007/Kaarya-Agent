"""
Local contract harness mirroring n8n/dukaan_voice_tool_gateway.n8n.json.

Used to verify scripts/test_n8n.sh and backend tool calls offline when a live
n8n + Google Sheets instance is not reachable. Reads seed rows from sheets/*.csv
into memory so test runs do not mutate the repository CSV files.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import secrets
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SHEETS_DIR = ROOT / "sheets"

KNOWN_TOOLS = {"check_stock", "get_customer_balance", "add_credit_entry", "create_reorder"}
SENSITIVE_TOOLS = {"add_credit_entry", "create_reorder"}


def _load_csv(name: str) -> list[dict[str, str]]:
    with (SHEETS_DIR / name).open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class InMemorySheetStore:
    def __init__(self, expected_key: str) -> None:
        self.expected_key = expected_key
        self.inventory: list[dict[str, str]] = _load_csv("Inventory.csv")
        self.ledger: list[dict[str, str]] = _load_csv("Ledger.csv")
        self.reorders: list[dict[str, str]] = _load_csv("Reorders.csv")
        self.audit_log: list[dict[str, str]] = _load_csv("AuditLog.csv")

    @staticmethod
    def _is_str(v: Any, max_len: int = 80) -> bool:
        return isinstance(v, str) and 0 < len(v.strip()) <= max_len

    def handle(self, api_key: str | None, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if not api_key or not secrets.compare_digest(api_key, self.expected_key):
            return 401, {
                "success": False,
                "status": "error",
                "error": {"code": "unauthorized", "message": "Invalid or missing X-API-Key"},
            }

        tool = body.get("tool")
        raw_args = body.get("args") or {}
        if tool not in KNOWN_TOOLS:
            return 400, {
                "success": False,
                "status": "error",
                "error": {"code": "unknown_tool", "message": f"Unknown tool: {tool}"},
            }

        args: dict[str, Any] = {}
        if tool in {"check_stock", "create_reorder"}:
            if not self._is_str(raw_args.get("item")):
                return 400, {
                    "success": False,
                    "status": "error",
                    "error": {"code": "invalid_args", "message": "item is required (max 80 chars)"},
                }
            args["item"] = raw_args["item"].strip()

        if tool in {"get_customer_balance", "add_credit_entry"}:
            if not self._is_str(raw_args.get("customer")):
                return 400, {
                    "success": False,
                    "status": "error",
                    "error": {"code": "invalid_args", "message": "customer is required (max 80 chars)"},
                }
            args["customer"] = raw_args["customer"].strip()

        if tool == "add_credit_entry":
            try:
                amt = float(raw_args.get("amount"))
            except (TypeError, ValueError):
                amt = float("nan")
            if not math.isfinite(amt) or amt <= 0 or amt > 50000:
                return 400, {
                    "success": False,
                    "status": "error",
                    "error": {"code": "invalid_args", "message": "amount must be between 0 and 50000"},
                }
            if raw_args.get("entry_type") not in {"credit_given", "payment_received"}:
                return 400, {
                    "success": False,
                    "status": "error",
                    "error": {"code": "invalid_args", "message": "entry_type must be credit_given or payment_received"},
                }
            args["amount"] = round(amt, 2)
            args["entry_type"] = raw_args["entry_type"]
            note = raw_args.get("note")
            args["note"] = note[:200] if isinstance(note, str) else ""

        if tool == "create_reorder":
            q = raw_args.get("qty")
            if isinstance(q, bool) or not isinstance(q, int) or q < 1 or q > 1000:
                return 400, {
                    "success": False,
                    "status": "error",
                    "error": {"code": "invalid_args", "message": "qty must be an integer 1-1000"},
                }
            args["qty"] = q

        if tool in SENSITIVE_TOOLS:
            if not self._is_str(body.get("idempotency_key"), 120):
                return 400, {
                    "success": False,
                    "status": "error",
                    "error": {"code": "missing_idempotency_key", "message": "idempotency_key is required for write tools"},
                }
            if body.get("confirmed") is not True:
                return 409, {
                    "success": False,
                    "status": "error",
                    "error": {
                        "code": "confirmation_required",
                        "message": "Read the details back to the user, get an explicit yes, then call again with confirmed=true",
                    },
                }

        idem = body.get("idempotency_key") or f"read-{int(time.time() * 1000)}-{secrets.token_hex(3)}"
        session_id = str(body.get("session_id") or "unknown")

        # Idempotency Lookup in AuditLog
        for row in self.audit_log:
            if row.get("idempotency_key") == idem:
                try:
                    prev = json.loads(row.get("result") or "{}")
                except json.JSONDecodeError:
                    prev = {"success": True, "status": "ok", "message": "Already processed."}
                prev["duplicate"] = True
                return 200, prev

        # Execute tool
        now_iso = datetime.now(timezone.utc).isoformat()
        if tool == "check_stock":
            result = self._check_stock(args["item"])
        elif tool == "get_customer_balance":
            result = self._get_customer_balance(args["customer"])
        elif tool == "add_credit_entry":
            entry_id = f"L-{idem}"
            self.ledger.append(
                {
                    "entry_id": entry_id,
                    "date": now_iso,
                    "customer": args["customer"],
                    "type": args["entry_type"],
                    "amount": str(args["amount"]),
                    "note": args["note"],
                    "idempotency_key": idem,
                }
            )
            verb = "credit of" if args["entry_type"] == "credit_given" else "payment of"
            result = {
                "status": "ok",
                "message": f"Recorded {verb} Rs {args['amount']} for {args['customer']}.",
                "data": {"entry_id": entry_id},
            }
        else:  # create_reorder
            request_id = f"R-{idem}"
            self.reorders.append(
                {
                    "request_id": request_id,
                    "date": now_iso,
                    "item": args["item"],
                    "qty": str(args["qty"]),
                    "status": "pending_owner_send",
                    "idempotency_key": idem,
                }
            )
            result = {
                "status": "ok",
                "message": f"Reorder request saved: {args['qty']} x {args['item']} (pending owner send).",
                "data": {"request_id": request_id},
            }

        response = {
            "success": result["status"] == "ok",
            "status": result["status"],
            "message": result["message"],
            "data": result.get("data"),
            "duplicate": False,
        }

        self.audit_log.append(
            {
                "timestamp": now_iso,
                "idempotency_key": idem,
                "session_id": session_id,
                "tool": tool,
                "args": json.dumps(args),
                "status": response["status"],
                "result": json.dumps(response),
            }
        )
        return 200, response

    def _check_stock(self, item: str) -> dict[str, Any]:
        q = item.lower()
        rows = [r for r in self.inventory if r.get("item_name")]

        def names_of(r: dict[str, str]) -> list[str]:
            parts = [r["item_name"]] + str(r.get("aliases") or "").split(",")
            return [p.strip().lower() for p in parts if p.strip()]

        matches = [r for r in rows if q in names_of(r)]
        if not matches:
            matches = [r for r in rows if any(q in n or n in q for n in names_of(r))]
        if not matches:
            return {
                "status": "not_found",
                "message": f'No inventory item matches "{item}". Do not guess; ask the user to rephrase.',
            }
        if len(matches) > 1:
            return {
                "status": "ambiguous",
                "message": "Multiple items match. Ask the user which one.",
                "data": {"candidates": [m["item_name"] for m in matches]},
            }
        m = matches[0]
        qty = float(m["qty"])
        reorder_level = float(m["reorder_level"])
        it = {
            "sku": m["sku"],
            "item": m["item_name"],
            "qty": qty,
            "unit": m["unit"],
            "reorder_level": reorder_level,
            "low_stock": qty <= reorder_level,
            "supplier": m.get("supplier", ""),
        }
        suffix = " (low, at or below reorder level)" if it["low_stock"] else ""
        return {
            "status": "ok",
            "message": f"{it['item']}: {it['qty']:g} {it['unit']} in stock{suffix}.",
            "data": it,
        }

    def _get_customer_balance(self, customer: str) -> dict[str, Any]:
        q = customer.lower()
        rows = [r for r in self.ledger if r.get("customer")]
        exact = [r for r in rows if r["customer"].strip().lower() == q]
        hit = exact if exact else [r for r in rows if q in r["customer"].lower()]
        names = list(dict.fromkeys(r["customer"].strip() for r in hit))
        if not names:
            return {
                "status": "not_found",
                "message": f'No ledger records for "{customer}". Do not invent a balance.',
            }
        if len(names) > 1:
            return {
                "status": "ambiguous",
                "message": "Multiple customers match. Ask which one.",
                "data": {"candidates": names},
            }
        bal = 0.0
        for r in hit:
            amt = float(r.get("amount") or 0)
            bal += amt if r.get("type") == "credit_given" else -amt
        last = [
            {
                "date": r["date"],
                "type": r["type"],
                "amount": float(r["amount"]),
                "note": r.get("note", ""),
            }
            for r in hit[-3:]
        ]
        adv = " (customer is in advance)" if bal < 0 else ""
        return {
            "status": "ok",
            "message": f"{names[0]} owes Rs {bal:.2f}{adv}.",
            "data": {"customer": names[0], "balance": bal, "last_entries": last},
        }


def make_handler(store: InMemorySheetStore) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/webhook/voice-tool":
                self._send(404, {"error": "not_found"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                self._send(400, {"success": False, "status": "error", "error": {"code": "invalid_json", "message": "Invalid JSON"}})
                return
            code, payload = store.handle(self.headers.get("X-API-Key"), body)
            self._send(code, payload)

        def _send(self, code: int, payload: dict[str, Any]) -> None:
            data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5678)
    args = parser.parse_args()
    secret = os.environ.get("N8N_SECRET", "dev-n8n-secret")
    store = InMemorySheetStore(secret)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(store))
    print(f"Mock n8n gateway listening on http://{args.host}:{args.port}/webhook/voice-tool", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
