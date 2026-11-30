"""Live test suite for the n8n Tool Gateway. Standard library only.
Usage:  N8N_WEBHOOK_URL=... N8N_SECRET=... python scripts/test_n8n.py
WARNING: write tests add REAL rows (note='AUTOTEST') to Ledger/Reorders/AuditLog. Delete them afterwards.
"""
import json, os, sys, time, urllib.request, urllib.error

URL = os.environ.get("N8N_WEBHOOK_URL")
SECRET = os.environ.get("N8N_SECRET")
if not URL or not SECRET:
    sys.exit("Set N8N_WEBHOOK_URL and N8N_SECRET first.")

def call(payload, key=SECRET):
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-API-Key": key})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try: return e.code, json.loads(raw)
        except Exception: return e.code, {"raw": raw.decode(errors="replace")}

results = []
def check(name, cond, detail=""):
    results.append(cond)
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else f"   -> {detail}"))

RUN = str(int(time.time()))
def write(tool, args, idem, confirmed=True):
    return call({"tool": tool, "args": args, "idempotency_key": idem, "confirmed": confirmed, "session_id": "autotest"})

# --- auth / validation ---
s, b = call({"tool": "check_stock", "args": {"item": "sugar"}}, key="wrong-key")
check("bad API key rejected (401/403)", s in (401, 403), (s, b))

s, b = call({"tool": "drop_tables", "args": {}})
check("unknown tool -> 400", s == 400 and b.get("error", {}).get("code") == "unknown_tool", (s, b))

s, b = call({"tool": "check_stock", "args": {}})
check("missing arg -> 400", s == 400, (s, b))

# --- reads ---
s, b = call({"tool": "check_stock", "args": {"item": "cheeni"}})
check("check_stock via Hinglish alias 'cheeni'", s == 200 and b.get("status") == "ok" and b["data"]["item"] == "Sugar", (s, b))
check("low-stock flag set for sugar (12 <= 20)", b.get("data", {}).get("low_stock") is True, b)

s, b = call({"tool": "check_stock", "args": {"item": "zzz-nonexistent"}})
check("unknown item -> not_found (no guessing)", s == 200 and b.get("status") == "not_found", (s, b))

s, b = call({"tool": "get_customer_balance", "args": {"customer": "Sharma ji"}})
check("get_customer_balance Sharma ji", s == 200 and b.get("status") == "ok", (s, b))
start_bal = (b.get("data") or {}).get("balance")

s, b = call({"tool": "get_customer_balance", "args": {"customer": "Nobody Here"}})
check("unknown customer -> not_found", b.get("status") == "not_found", (s, b))

# --- write guards ---
s, b = write("add_credit_entry", {"customer": "Sharma ji", "amount": 10, "entry_type": "credit_given"}, "x-" + RUN, confirmed=False)
check("write without confirmation -> 409", s == 409 and b["error"]["code"] == "confirmation_required", (s, b))

s, b = call({"tool": "add_credit_entry", "confirmed": True, "args": {"customer": "Sharma ji", "amount": 10, "entry_type": "credit_given"}})
check("write without idempotency_key -> 400", s == 400, (s, b))

s, b = write("add_credit_entry", {"customer": "Sharma ji", "amount": -5, "entry_type": "credit_given"}, "neg-" + RUN)
check("negative amount -> 400", s == 400, (s, b))

s, b = write("add_credit_entry", {"customer": "Sharma ji", "amount": 999999, "entry_type": "credit_given"}, "big-" + RUN)
check("amount over limit -> 400", s == 400, (s, b))

# --- real write + replay safety ---
idem = "autotest-credit-" + RUN
args = {"customer": "Sharma ji", "amount": 450, "entry_type": "credit_given", "note": "AUTOTEST"}
s, b = write("add_credit_entry", args, idem)
check("confirmed write succeeds", s == 200 and b.get("success") is True and b.get("duplicate") is False, (s, b))

time.sleep(2)  # let Sheets settle before replay lookup
s, b2 = write("add_credit_entry", args, idem)
check("replay returns duplicate=true", s == 200 and b2.get("duplicate") is True, (s, b2))

s, b3 = call({"tool": "get_customer_balance", "args": {"customer": "Sharma ji"}})
end_bal = (b3.get("data") or {}).get("balance")
check("balance increased by exactly 450 (replay did NOT double-write)",
      start_bal is not None and end_bal is not None and abs((end_bal - start_bal) - 450) < 0.01,
      f"start={start_bal} end={end_bal}")

# --- reorder ---
ridem = "autotest-reorder-" + RUN
s, b = write("create_reorder", {"item": "Sugar", "qty": 50}, ridem)
check("reorder write succeeds", s == 200 and b.get("success") is True, (s, b))
time.sleep(2)
s, b = write("create_reorder", {"item": "Sugar", "qty": 50}, ridem)
check("reorder replay -> duplicate", b.get("duplicate") is True, (s, b))

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
