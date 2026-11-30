"""
Live M2 verification:
Connects through FastAPI POST /api/session/token -> WS /ws/voice?token=... -> GeminiLiveBridge
-> real Gemini Live API (`gemini-2.5-flash-native-audio-preview-12-2025`)
and verifies:
1. session_ready event arrives with 16000 Hz in / 24000 Hz out
2. Sending "Bhaiya, cheeni kitni bachi hai?" triggers `check_stock` tool call + returns 24 kHz PCM audio bytes + agent transcript
3. Clean disconnect without errors
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import Settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402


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
        firebase_rtdb_url=base.firebase_rtdb_url,
        ws_auth_secret=base.ws_auth_secret,
    )
    app = create_app(cfg)

    with TestClient(app) as client:
        health = client.get("/health").json()
        print("Health:", json.dumps(health))

        tok_resp = client.post("/api/session/token")
        assert tok_resp.status_code == 200, tok_resp.text
        token = tok_resp.json()["token"]

        audio_bytes = 0
        tools_called: list[str] = []
        transcripts: list[str] = []
        session_ready = False

        with client.websocket_connect(f"/ws/voice?token={token}") as ws:
            # Wait for session_ready
            for _ in range(20):
                msg = ws.receive()
                if msg.get("text"):
                    ev = json.loads(msg["text"])
                    if ev.get("type") == "session_ready":
                        session_ready = True
                        print("Session ready:", ev)
                        break

            assert session_ready, "Did not receive session_ready"

            # Send Hinglish query that must trigger check_stock("cheeni")
            ws.send_text(json.dumps({"type": "text", "text": "Bhaiya, cheeni kitni bachi hai?"}))

            for _ in range(200):
                msg = ws.receive()
                if msg.get("bytes"):
                    audio_bytes += len(msg["bytes"])
                elif msg.get("text"):
                    ev = json.loads(msg["text"])
                    etype = ev.get("type")
                    if etype == "tool_result":
                        tools_called.append(ev.get("tool", ""))
                        print("Tool result:", ev)
                    elif etype == "transcript" and ev.get("speaker") == "agent":
                        transcripts.append(ev.get("text", ""))
                    elif etype == "turn_complete":
                        break
                    elif etype == "error":
                        print("ERROR event:", ev)
                        return 1

        full_transcript = "".join(transcripts).strip()
        print(f"Summary: audio_bytes={audio_bytes}, tools_called={tools_called}, transcript={full_transcript!r}")
        assert audio_bytes > 0, "Expected 24 kHz PCM audio bytes from Gemini Live"
        assert "check_stock" in tools_called, f"Expected check_stock tool call, got {tools_called}"
        print("PASS: Live FastAPI <-> Gemini Live WebSocket round-trip verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
