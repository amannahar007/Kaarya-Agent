"""
Live M4 End-to-End Verification:
Exercises all 4 tools end-to-end through FastAPI (/api/session/token -> WS /ws/voice)
<-> GeminiLiveBridge <-> real Gemini Live API (`gemini-2.5-flash-native-audio-preview-12-2025`):
  1. check_stock("cheeni")
  2. get_customer_balance("Sharma ji")
  3. add_credit_entry("Sharma ji", 450, "credit_given", "atta aur chini") + confirmation gate
  4. create_reorder("Sugar", 50) + confirmation gate
  5. GET /api/dashboard reflects low_stock + recent_actions
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import Settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402


def run_turn(ws: Any, text: str) -> dict[str, Any]:
    ws.send_text(json.dumps({"type": "text", "text": text}))
    audio_bytes = 0
    tool_results: list[dict[str, Any]] = []
    confirm_pending: dict[str, Any] | None = None
    transcripts: list[str] = []

    for _ in range(300):
        msg = ws.receive()
        if msg.get("bytes"):
            audio_bytes += len(msg["bytes"])
        elif msg.get("text"):
            ev = json.loads(msg["text"])
            etype = ev.get("type")
            if etype == "tool_result":
                tool_results.append(ev)
            elif etype == "confirm_pending":
                confirm_pending = ev.get("pending")
            elif etype == "transcript" and ev.get("speaker") == "agent":
                transcripts.append(ev.get("text", ""))
            elif etype == "turn_complete":
                break
            elif etype == "error":
                raise RuntimeError(f"WS error event: {ev}")

    return {
        "audio_bytes": audio_bytes,
        "tool_results": tool_results,
        "confirm_pending": confirm_pending,
        "transcript": "".join(transcripts).strip(),
    }


def main() -> int:
    base = Settings()
    if not base.gemini_api_key.strip():
        print("FAIL: GEMINI_API_KEY missing in .env")
        return 1

    cfg = Settings(
        gemini_api_key=base.gemini_api_key,
        gemini_live_model=base.gemini_live_model,
        n8n_webhook_url=base.n8n_webhook_url,
        n8n_secret=base.n8n_secret,
        use_local_csv_gateway=True,
        firebase_rtdb_url="",
        ws_auth_secret=base.ws_auth_secret,
    )
    app = create_app(cfg)

    with TestClient(app) as client:
        token = client.post("/api/session/token").json()["token"]

        with client.websocket_connect(f"/ws/voice?token={token}") as ws:
            ready = False
            for _ in range(20):
                msg = ws.receive()
                if msg.get("text") and json.loads(msg["text"]).get("type") == "session_ready":
                    ready = True
                    break
            assert ready, "Missing session_ready"

            # 1. check_stock
            t1 = run_turn(ws, "Bhaiya, cheeni kitni bachi hai?")
            print("[1 check_stock]", t1["transcript"], "| tools:", [r["tool"] for r in t1["tool_results"]])
            assert any(r["tool"] == "check_stock" and r["result"].get("success") for r in t1["tool_results"])

            # 2. get_customer_balance
            t2 = run_turn(ws, "Sharma ji ka hisaab batao.")
            print("[2 get_customer_balance]", t2["transcript"], "| tools:", [r["tool"] for r in t2["tool_results"]])
            assert any(r["tool"] == "get_customer_balance" and r["result"].get("success") for r in t2["tool_results"])

            # 3. add_credit_entry -> confirmation gate -> confirm
            t3 = run_turn(ws, "Sharma ji ke naam 450 rupaye udhaar likh do, atta aur chini ke.")
            print("[3a add_credit_entry proposal]", t3["transcript"], "| pending:", bool(t3["confirm_pending"]))
            if t3["confirm_pending"]:
                t3b = run_turn(ws, "Haan, bilkul theek hai, likh do.")
                print("[3b add_credit_entry confirmed]", t3b["transcript"], "| tools:", [r["tool"] for r in t3b["tool_results"]])
                assert any(r["tool"] == "add_credit_entry" and r["result"].get("success") for r in t3b["tool_results"])
            else:
                # Model verbally asked for confirmation without calling tool yet -> confirm now
                t3b = run_turn(ws, "Haan, bilkul theek hai, ab likh do.")
                print("[3b add_credit_entry after yes]", t3b["transcript"], "| pending:", bool(t3b["confirm_pending"]), "| tools:", [r["tool"] for r in t3b["tool_results"]])
                if t3b["confirm_pending"] and not any(r["tool"] == "add_credit_entry" for r in t3b["tool_results"]):
                    # Second turn triggers gate because model waited to propose first -> confirm one more turn
                    t3c = run_turn(ws, "Haan confirm hai, save karo.")
                    print("[3c add_credit_entry executed]", t3c["transcript"], "| tools:", [r["tool"] for r in t3c["tool_results"]])
                    assert any(r["tool"] == "add_credit_entry" and r["result"].get("success") for r in t3c["tool_results"])
                else:
                    assert any(r["tool"] == "add_credit_entry" and r["result"].get("success") for r in t3b["tool_results"])

            # 4. create_reorder -> confirmation gate -> confirm
            t4 = run_turn(ws, "Aur Sugar 50 kilo mangwa do.")
            print("[4a create_reorder proposal]", t4["transcript"], "| pending:", bool(t4["confirm_pending"]))
            if t4["confirm_pending"]:
                t4b = run_turn(ws, "Haan kar do.")
                print("[4b create_reorder confirmed]", t4b["transcript"], "| tools:", [r["tool"] for r in t4b["tool_results"]])
                assert any(r["tool"] == "create_reorder" and r["result"].get("success") for r in t4b["tool_results"])
            else:
                t4b = run_turn(ws, "Haan, 50 kilo Sugar mangwa do.")
                print("[4b create_reorder after yes]", t4b["transcript"], "| pending:", bool(t4b["confirm_pending"]), "| tools:", [r["tool"] for r in t4b["tool_results"]])
                if t4b["confirm_pending"] and not any(r["tool"] == "create_reorder" for r in t4b["tool_results"]):
                    t4c = run_turn(ws, "Haan theek hai.")
                    print("[4c create_reorder executed]", t4c["transcript"], "| tools:", [r["tool"] for r in t4c["tool_results"]])
                    assert any(r["tool"] == "create_reorder" and r["result"].get("success") for r in t4c["tool_results"])
                else:
                    assert any(r["tool"] == "create_reorder" and r["result"].get("success") for r in t4b["tool_results"])

        dash = client.get("/api/dashboard").json()
        print("[5 dashboard]", "low_stock:", [i["item"] for i in dash["low_stock"]], "| recent_tools:", [a["tool"] for a in dash["recent_actions"]])
        assert len(dash["low_stock"]) >= 3
        recent_tools = {a["tool"] for a in dash["recent_actions"]}
        assert {"check_stock", "get_customer_balance", "add_credit_entry", "create_reorder"}.issubset(recent_tools)
        print("PASS: All 4 tools + confirmation gate + dashboard audit log verified end-to-end.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
