"""
Probe Gemini Live API (available bidi models + text/audio round-trip) and Firebase RTDB.
Reads credentials from .env (never prints secrets).
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


async def probe_firebase() -> None:
    fb_url = (os.environ.get("FIREBASE_RTDB_URL") or "").rstrip("/")
    if not fb_url:
        print("FIREBASE: skipped (FIREBASE_RTDB_URL not set)")
        return
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(f"{fb_url}/.json?shallow=true")
        print(f"FIREBASE GET /.json?shallow=true -> HTTP {r.status_code}: {r.text[:200]}")
        probe_payload = {"ok": True, "source": "dukaan_voice_m2_probe"}
        put_r = await client.put(f"{fb_url}/_probe.json", json=probe_payload)
        print(f"FIREBASE PUT /_probe.json -> HTTP {put_r.status_code}: {put_r.text[:200]}")
        if put_r.status_code == 200:
            await client.delete(f"{fb_url}/_probe.json")


async def probe_gemini() -> None:
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        print("GEMINI: skipped (GEMINI_API_KEY not set)")
        return

    for api_ver in ("v1beta", "v1alpha"):
        print(f"\n--- Probing Gemini Models ({api_ver}) ---")
        client = genai.Client(api_key=api_key, http_options={"api_version": api_ver})
        try:
            models = list(client.models.list())
            live_candidates = []
            for m in models:
                actions = getattr(m, "supported_actions", None) or []
                name = getattr(m, "name", "")
                if any("bidi" in str(a).lower() or "live" in str(a).lower() for a in actions) or "live" in name.lower() or "native-audio" in name.lower():
                    live_candidates.append((name, actions))
            print(f"Total models: {len(models)}; live/audio candidates: {len(live_candidates)}")
            for name, actions in live_candidates[:15]:
                print(f"  - {name} | actions={actions}")
        except Exception as e:
            print(f"list models ({api_ver}) error: {type(e).__name__}: {e}")

    # Test Live connection with candidate models
    configured_model = (os.environ.get("GEMINI_LIVE_MODEL") or "gemini-2.5-flash-native-audio-preview-12-2025").strip()
    candidates = [
        configured_model,
        "gemini-2.5-flash-native-audio-preview-09-2025",
        "gemini-2.0-flash-live-001",
    ]
    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    for model_id in dict.fromkeys(candidates):
        print(f"\n--- Testing Live Connect: {model_id} (AUDIO + output_audio_transcription) ---")
        try:
            config = types.LiveConnectConfig(
                response_modalities=[types.Modality.AUDIO],
                output_audio_transcription=types.AudioTranscriptionConfig(),
                system_instruction=types.Content(
                    parts=[types.Part.from_text(text="Reply in one short Hinglish sentence.")]
                ),
            )
            async with client.aio.live.connect(model=model_id, config=config) as session:
                print(f"CONNECTED: {model_id}")
                await session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part.from_text(text="Namaste, test check")]),
                    turn_complete=True,
                )
                audio_bytes = 0
                transcript_parts: list[str] = []
                async for msg in session.receive():
                    sc = msg.server_content
                    if sc:
                        if sc.model_turn:
                            for p in sc.model_turn.parts:
                                if p.inline_data and p.inline_data.data:
                                    audio_bytes += len(p.inline_data.data)
                        if sc.output_transcription and sc.output_transcription.text:
                            transcript_parts.append(sc.output_transcription.text)
                        if sc.turn_complete:
                            break
                print(f"ROUND-TRIP OK: audio_bytes={audio_bytes}, transcript={''.join(transcript_parts)!r}")
                break
        except Exception as e:
            print(f"LIVE ERROR ({model_id}): {type(e).__name__}: {e}")


async def main() -> None:
    await probe_firebase()
    await probe_gemini()


if __name__ == "__main__":
    asyncio.run(main())
