"""
In-process verification of the M1 n8n Tool Gateway contract and updated seed CSV data.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_n8n_gateway import InMemorySheetStore  # noqa: E402


def main() -> int:
    secret = "test-secret"
    store = InMemorySheetStore(secret)
    initial_ledger_rows = len(store.ledger)
    initial_reorder_rows = len(store.reorders)

    checks: list[tuple[str, bool, str]] = []

    # 1. Valid read: check_stock (cheeni -> Sugar, qty 12 <= 20, low_stock=True)
    code, body = store.handle(secret, {"tool": "check_stock", "args": {"item": "cheeni"}, "session_id": "m1-test"})
    checks.append((
        "Valid read (check_stock: cheeni -> Sugar)",
        code == 200 and body["success"] is True and body["data"]["item"] == "Sugar" and body["data"]["low_stock"] is True and body["data"]["qty"] == 12.0,
        f"code={code} body={body}",
    ))

    # 2. Valid read: get_customer_balance (Sharma ji -> 800 - 300 = 500)
    code, body = store.handle(secret, {"tool": "get_customer_balance", "args": {"customer": "Sharma ji"}, "session_id": "m1-test"})
    checks.append((
        "Valid read (get_customer_balance: Sharma ji = 500)",
        code == 200 and body["success"] is True and body["data"]["balance"] == 500.0,
        f"code={code} body={body}",
    ))

    # 3. Not found read
    code, body = store.handle(secret, {"tool": "check_stock", "args": {"item": "zzz-nonexistent"}, "session_id": "m1-test"})
    checks.append((
        "Not found stock lookup",
        code == 200 and body["success"] is False and body["status"] == "not_found",
        f"code={code} body={body}",
    ))

    # 4. Valid write: add_credit_entry (+450 -> 950)
    write_payload = {
        "tool": "add_credit_entry",
        "args": {"customer": "Sharma ji", "amount": 450, "entry_type": "credit_given", "note": "AUTOTEST"},
        "idempotency_key": "m1-credit-1",
        "confirmed": True,
        "session_id": "m1-test",
    }
    code, body = store.handle(secret, write_payload)
    checks.append((
        "Valid write (add_credit_entry)",
        code == 200 and body["success"] is True and body["duplicate"] is False and len(store.ledger) == initial_ledger_rows + 1,
        f"code={code} ledger_rows={len(store.ledger)} body={body}",
    ))

    # 5. Replayed write: duplicate=true and NO second row added
    code, body = store.handle(secret, write_payload)
    checks.append((
        "Replayed write (duplicate=true, row count unchanged)",
        code == 200 and body["success"] is True and body["duplicate"] is True and len(store.ledger) == initial_ledger_rows + 1,
        f"code={code} ledger_rows={len(store.ledger)} body={body}",
    ))

    # 6. Balance check after replay (500 + 450 = 950)
    code, body = store.handle(secret, {"tool": "get_customer_balance", "args": {"customer": "Sharma ji"}, "session_id": "m1-test"})
    checks.append((
        "Balance increased by exactly 450 after replay",
        code == 200 and body["data"]["balance"] == 950.0,
        f"code={code} body={body}",
    ))

    # 7. Valid write: create_reorder
    code, body = store.handle(
        secret,
        {
            "tool": "create_reorder",
            "args": {"item": "Sugar", "qty": 50},
            "idempotency_key": "m1-reorder-1",
            "confirmed": True,
            "session_id": "m1-test",
        },
    )
    checks.append((
        "Valid write (create_reorder)",
        code == 200 and body["success"] is True and body["duplicate"] is False and len(store.reorders) == initial_reorder_rows + 1,
        f"code={code} reorder_rows={len(store.reorders)} body={body}",
    ))

    # 8. Missing confirmation -> 409
    code, body = store.handle(
        secret,
        {
            "tool": "add_credit_entry",
            "args": {"customer": "Sharma ji", "amount": 10, "entry_type": "credit_given"},
            "idempotency_key": "m1-unconfirmed",
            "confirmed": False,
            "session_id": "m1-test",
        },
    )
    checks.append((
        "Missing confirmation (409 confirmation_required)",
        code == 409 and body["error"]["code"] == "confirmation_required",
        f"code={code} body={body}",
    ))

    # 9. Bad API key -> 401
    code, body = store.handle("wrong-key", {"tool": "check_stock", "args": {"item": "sugar"}})
    checks.append((
        "Bad API key (401 unauthorized)",
        code == 401 and body["error"]["code"] == "unauthorized",
        f"code={code} body={body}",
    ))

    # 10. Bad args -> 400
    code, body = store.handle(
        secret,
        {
            "tool": "add_credit_entry",
            "args": {"customer": "Sharma ji", "amount": -5, "entry_type": "credit_given"},
            "idempotency_key": "m1-badargs",
            "confirmed": True,
        },
    )
    checks.append((
        "Bad args (400 invalid_args)",
        code == 400 and body["error"]["code"] == "invalid_args",
        f"code={code} body={body}",
    ))

    # 11. Unknown tool -> 400
    code, body = store.handle(secret, {"tool": "drop_tables", "args": {}})
    checks.append((
        "Unknown tool (400 unknown_tool)",
        code == 400 and body["error"]["code"] == "unknown_tool",
        f"code={code} body={body}",
    ))

    passed = 0
    for name, ok, detail in checks:
        if ok:
            print(f"[PASS] {name}")
            passed += 1
        else:
            print(f"[FAIL] {name} -> {detail}")

    print(f"Summary: {passed}/{len(checks)} checks passed.")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
