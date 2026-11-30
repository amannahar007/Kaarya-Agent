"""Live test suite for the 'Voice Agent - Action Router' n8n workflow. Standard library only.
  N8N_WEBHOOK_URL=https://kaaryaaaaa.app.n8n.cloud/webhook/voice-agent-action N8N_SECRET=... python scripts/test_n8n_orders.py
Needs: workflow ACTIVE, Header Auth credential (X-API-Key) attached to the webhook.
Writes: creates ONE test order (TEST-<timestamp>), updates it, then deletes it (self-cleaning).
Never sends emails: notify is only tested without confirmation (preview).
NOTE: the workflow returns HTTP 200 for business errors, so we assert on body.success / body.error_code.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

URL = os.environ.get("N8N_WEBHOOK_URL")
SECRET = os.environ.get("N8N_SECRET")
if not URL or not SECRET:
    sys.exit("Set N8N_WEBHOOK_URL and N8N_SECRET.")
SESSION = "autotest-" + str(int(time.time()))


def call(intent, entities=None, key=SECRET, session=SESSION):
    body = {
        "session_id": session,
        "user_id": "autotest",
        "intent": intent,
        "language": "en",
        "entities": entities or {},
    }
    req = urllib.request.Request(
        URL,
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "X-API-Key": key},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw.decode(errors="replace")}


res = []


def check(name, cond, detail=""):
    res.append(bool(cond))
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else f"   -> {detail}"))


s, b = call("generate_report", key="wrong")
check("wrong key rejected (401/403)", s in (401, 403), (s, b))
s, b = call("generate_report")
check("generate_report ok", s == 200 and b.get("success") and "total" in b.get("data", {}), (s, b))
s, b = call("drop_everything")
check("unknown intent -> UNKNOWN_INTENT", b.get("error_code") == "UNKNOWN_INTENT", b)
s, b = call("get_order")
check("get_order without ref -> MISSING_PARAMETERS", b.get("error_code") == "MISSING_PARAMETERS", b)
s, b = call("get_order", {"order_ref": "ORD-1001"})
check("get_order ORD-1001 found", b.get("success") and b["data"]["count"] == 1, b)
s, b = call("get_order", {"order_ref": "NOPE-999"})
check("get_order unknown -> NOT_FOUND", b.get("error_code") == "NOT_FOUND", b)
s, b = call("search_orders", {"status": "pending"})
check("search_orders pending", b.get("success") and b["data"]["count"] >= 1, b)
s, b = call("update_order_status", {"order_ref": "ORD-1001", "status": "teleported"})
check("invalid status -> INVALID_PARAMETERS", b.get("error_code") == "INVALID_PARAMETERS", b)
s, b = call("create_order", {"order_ref": "X"})
check("create_order missing fields -> MISSING_PARAMETERS", b.get("error_code") == "MISSING_PARAMETERS", b)

s, b = call("notify_delayed_supplier")
check(
    "notify without confirm -> preview only, requires_confirmation",
    b.get("requires_confirmation") is True and b.get("verified") is False,
    b,
)

# ---- write cycle on a throwaway order ----
ref = "TEST-" + str(int(time.time()))
ent = {"order_ref": ref, "customer_name": "AutoTest", "item": "Test item", "quantity": 1, "notes": "AUTOTEST"}
s, b = call("create_order", ent)
check("create_order succeeds + verified", b.get("success") and b.get("verified"), b)
time.sleep(1.5)
s, b = call("create_order", ent)
check("replay create_order -> DUPLICATE_OPERATION (no 2nd row)", b.get("error_code") == "DUPLICATE_OPERATION", b)
s, b = call("get_order", {"order_ref": ref})
check("exactly one test order exists", b.get("success") and b["data"]["count"] == 1, b)
s, b = call("update_order_status", {"order_ref": ref, "status": "shipped"})
check("update status -> shipped", b.get("success") and b["data"]["status"] == "shipped", b)
s, b = call("delete_order", {"order_ref": ref})
check("delete without confirm -> requires_confirmation", b.get("requires_confirmation") is True, b)
s, b = call("get_order", {"order_ref": ref})
check("order still exists after unconfirmed delete", b.get("success"), b)
time.sleep(1.5)
s, b = call("delete_order", {"order_ref": ref, "confirmed": True})
check("confirmed delete succeeds", b.get("success") and not b.get("requires_confirmation"), b)
s, b = call("get_order", {"order_ref": ref})
check("order gone after delete", b.get("error_code") == "NOT_FOUND", b)

print(f"\n{sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
