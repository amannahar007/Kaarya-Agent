"""
Gemini Live API session bridge and tool-call orchestrator for Dukaan Voice.

Official docs referenced:
- Live API Overview: https://ai.google.dev/gemini-api/docs/live
- Live API Tool Use: https://ai.google.dev/gemini-api/docs/live-tools
- Live API Session Management: https://ai.google.dev/gemini-api/docs/live-session

Audio format:
- Input:  Raw 16-bit PCM, 16 kHz, little-endian, mono ("audio/pcm;rate=16000")
- Output: Raw 16-bit PCM, 24 kHz, little-endian, mono
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from google import genai
from google.genai import types

from backend.app.agent.confirmation import ConfirmationGate
from backend.app.agent.orders_tools import (
    ORDERS_WRITE_TOOLS,
    OrdersRouterClient,
    build_orders_tool_declarations,
    validate_orders_args,
)
from backend.app.agent.prompt import (
    ORDERS_SYSTEM_INSTRUCTION,
    SYSTEM_INSTRUCTION,
    build_tool_declarations,
)
from backend.app.config import Settings
from backend.app.schemas import N8NToolResponse, SessionMetrics, WRITE_TOOLS
from backend.app.services.cache import TTLReadCache
from backend.app.services.firebase_rtdb import FirebaseRTDBClient
from backend.app.services.n8n_client import N8NClient

logger = logging.getLogger(__name__)

EmitEventFn = Callable[[dict[str, Any]], Awaitable[None]]
EmitAudioFn = Callable[[bytes], Awaitable[None]]


class ToolExecutor:
    """Executes tool calls from Gemini Live through validation, confirmation gate, n8n, and Firebase."""

    def __init__(
        self,
        *,
        session_id: str,
        n8n_client: N8NClient,
        gate: ConfirmationGate,
        orders_client: OrdersRouterClient | None = None,
        gateway_mode: str = "dukaan",
        firebase: FirebaseRTDBClient | None = None,
        emit_event: EmitEventFn | None = None,
        metrics: SessionMetrics | None = None,
        audit_sink: deque[dict[str, Any]] | None = None,
        cache: TTLReadCache | None = None,
    ) -> None:
        self.session_id = session_id
        self.n8n = n8n_client
        self.orders = orders_client
        self.gateway_mode = gateway_mode
        self.gate = gate
        self.firebase = firebase
        self.emit_event = emit_event
        self.metrics = metrics or SessionMetrics(session_id=session_id)
        self.audit_sink = audit_sink
        self.cache = cache

    async def _emit(self, event: dict[str, Any]) -> None:
        if self.emit_event is not None:
            await self.emit_event(event)

    async def execute_call(self, name: str, raw_args: dict[str, Any]) -> dict[str, Any]:
        """Run validation + confirmation gate + n8n + Firebase audit mirror for a single tool call."""
        await self._emit({"type": "state", "state": "tool-running", "tool": name})

        # Validate args before touching confirmation gate or n8n
        from backend.app.schemas import validate_tool_args
        from pydantic import ValidationError

        try:
            validated_args = (
                validate_orders_args(name, raw_args or {})
                if self.gateway_mode == "orders"
                else validate_tool_args(name, raw_args or {})
            )
        except (ValidationError, ValueError) as exc:
            self.metrics.tool_calls_total += 1
            err_payload = {
                "success": False,
                "status": "error",
                "message": f"Invalid arguments for {name}: {exc}. Ask the user for missing or corrected details.",
            }
            await self._emit({"type": "tool_result", "tool": name, "result": err_payload})
            return err_payload

        # Enforce server-side confirmation for write tools
        allowed, idem, pending = self.gate.check_write(name, validated_args)
        if not allowed and pending is not None:
            await self._emit({"type": "state", "state": "confirm"})
            await self._emit({"type": "confirm_pending", "pending": pending.model_dump()})
            return {
                "success": False,
                "status": "confirmation_required",
                "summary": pending.summary,
                "message": (
                    f"Confirmation required before executing {name}. "
                    f"Read back exact details to the user ({pending.summary}) and wait for an explicit yes."
                ),
            }

        self.metrics.tool_calls_total += 1
        write_set = ORDERS_WRITE_TOOLS if self.gateway_mode == "orders" else WRITE_TOOLS
        is_write = name in write_set
        if self.gateway_mode == "orders" and self.orders is not None:
            resp = await self.orders.call_intent(
                intent=name,
                raw_entities=validated_args,
                session_id=self.session_id,
                confirmed=is_write,
            )
        else:
            resp = await self.n8n.call_tool(
                tool=name,
                raw_args=validated_args,
                session_id=self.session_id,
                idempotency_key=idem,
                confirmed=is_write,
            )

        if resp.success:
            self.metrics.tool_calls_succeeded += 1

        if self.audit_sink is not None:
            self.audit_sink.appendleft(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "idempotency_key": idem,
                    "session_id": self.session_id,
                    "tool": name,
                    "args": validated_args,
                    "status": resp.status,
                    "message": resp.message,
                    "duplicate": resp.duplicate,
                }
            )
        if self.cache is not None and (is_write or name == "check_stock"):
            await self.cache.invalidate_prefix("dashboard:")
            await self.cache.invalidate_prefix("audit:")

        if self.firebase is not None:
            await self.firebase.record_audit_event(
                idempotency_key=idem,
                session_id=self.session_id,
                tool=name,
                args=validated_args,
                status=resp.status,
                message=resp.message,
                duplicate=resp.duplicate,
            )
            if name == "check_stock" and resp.status == "ok" and resp.data:
                if resp.data.get("low_stock"):
                    await self.firebase.update_low_stock_item(
                        str(resp.data.get("sku") or resp.data.get("item")),
                        resp.data,
                    )
            await self.firebase.record_session_metrics(self.session_id, self.metrics.model_dump())

        result_dict = resp.model_dump(exclude_none=True)
        await self._emit({"type": "tool_result", "tool": name, "args": validated_args, "result": result_dict})
        if is_write:
            await self._emit({"type": "confirm_cleared"})
        return result_dict

    async def execute_confirmed_from_ui(self, confirmation_id: str) -> dict[str, Any] | None:
        """Execute a pending write immediately when the user clicks Confirm in the UI."""
        pending = self.gate.grant_ui_confirmation(confirmation_id)
        if pending is None:
            return None
        return await self.execute_call(pending.tool, pending.args)


class GeminiLiveBridge:
    """Manages a bidirectional Gemini Live API session with tool gating and reconnection."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_id: str,
        n8n_client: N8NClient,
        orders_client: OrdersRouterClient | None = None,
        firebase: FirebaseRTDBClient | None,
        emit_event: EmitEventFn,
        emit_audio: EmitAudioFn,
        audit_sink: deque[dict[str, Any]] | None = None,
        cache: TTLReadCache | None = None,
    ) -> None:
        self.settings = settings
        self.session_id = session_id
        self.gateway_mode = settings.resolved_gateway_mode
        write_set = ORDERS_WRITE_TOOLS if self.gateway_mode == "orders" else WRITE_TOOLS
        self.gate = ConfirmationGate(session_id, write_tools=write_set)
        self.metrics = SessionMetrics(session_id=session_id)
        self.executor = ToolExecutor(
            session_id=session_id,
            n8n_client=n8n_client,
            orders_client=orders_client,
            gateway_mode=self.gateway_mode,
            gate=self.gate,
            firebase=firebase,
            emit_event=emit_event,
            metrics=self.metrics,
            audit_sink=audit_sink,
            cache=cache,
        )
        self.firebase = firebase
        self.emit_event = emit_event
        self.emit_audio = emit_audio

        self._client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options={"api_version": "v1beta"},
        )
        self._session: Any = None
        self._stop_event = asyncio.Event()
        self._tool_pending = asyncio.Event()
        self._tool_pending.set()  # set == NOT blocked; clear == tool call in flight
        self._resume_handle: str | None = None
        self._turn_start_monotonic: float | None = None
        self._first_audio_recorded_for_turn = False
        self._send_lock = asyncio.Lock()

    def build_config(self) -> types.LiveConnectConfig:
        resumption = types.SessionResumptionConfig(
            handle=self._resume_handle
        ) if self._resume_handle else types.SessionResumptionConfig()
        instruction = ORDERS_SYSTEM_INSTRUCTION if self.gateway_mode == "orders" else SYSTEM_INSTRUCTION
        tools = build_orders_tool_declarations() if self.gateway_mode == "orders" else build_tool_declarations()
        return types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=self.settings.gemini_voice_name
                    )
                )
            ),
            system_instruction=types.Content(
                parts=[types.Part.from_text(text=instruction)]
            ),
            tools=tools,
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            session_resumption=resumption,
            context_window_compression=types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()
            ),
        )

    async def run(self) -> None:
        """Connect to Gemini Live and maintain the receive loop with bounded backoff reconnect."""
        backoff = 0.5
        max_reconnects = 4

        while not self._stop_event.is_set():
            try:
                await self.emit_event({"type": "state", "state": "connecting"})
                async with self._client.aio.live.connect(
                    model=self.settings.gemini_live_model,
                    config=self.build_config(),
                ) as session:
                    self._session = session
                    backoff = 0.5
                    await self.emit_event(
                        {
                            "type": "session_ready",
                            "session_id": self.session_id,
                            "model": self.settings.gemini_live_model,
                            "input_sample_rate": 16000,
                            "output_sample_rate": 24000,
                        }
                    )
                    await self.emit_event({"type": "state", "state": "listening"})
                    await self._receive_loop(session)

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Gemini Live connection interrupted (%s): %s", self.session_id, exc)
                self._session = None
                if self._stop_event.is_set() or self.metrics.reconnects >= max_reconnects:
                    await self.emit_event(
                        {
                            "type": "error",
                            "code": "live_session_closed",
                            "message": f"Voice session disconnected: {exc}",
                        }
                    )
                    await self.emit_event({"type": "state", "state": "error"})
                    break
                self.metrics.reconnects += 1
                await self.emit_event(
                    {
                        "type": "reconnecting",
                        "attempt": self.metrics.reconnects,
                        "resumable": bool(self._resume_handle),
                    }
                )
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 5.0)
            finally:
                self._session = None

    async def _receive_loop(self, session: Any) -> None:
        user_transcript_buf: list[str] = []

        while not self._stop_event.is_set():
            go_away_received = False
            got_any = False
            async for msg in session.receive():
                got_any = True
                if self._stop_event.is_set():
                    break

                if msg.session_resumption_update and msg.session_resumption_update.resumable:
                    if msg.session_resumption_update.new_handle:
                        self._resume_handle = msg.session_resumption_update.new_handle

                if msg.go_away:
                    logger.info("Gemini Live GoAway received for %s; will reconnect cleanly.", self.session_id)
                    go_away_received = True
                    break

                if msg.tool_call and msg.tool_call.function_calls:
                    # Gate realtime audio input until send_tool_response finishes (prevents WS 1008 policy error).
                    self._tool_pending.clear()
                    try:
                        # Flush any accumulated user speech transcript into confirmation gate before tool runs
                        if user_transcript_buf:
                            self.gate.register_user_utterance("".join(user_transcript_buf))
                            user_transcript_buf.clear()

                        function_responses: list[types.FunctionResponse] = []
                        for fc in msg.tool_call.function_calls:
                            result_dict = await self.executor.execute_call(fc.name, dict(fc.args or {}))
                            function_responses.append(
                                types.FunctionResponse(
                                    name=fc.name,
                                    id=fc.id,
                                    response={"result": result_dict},
                                )
                            )
                        async with self._send_lock:
                            await session.send_tool_response(function_responses=function_responses)
                    finally:
                        self._tool_pending.set()
                    await self.emit_event({"type": "metrics", "metrics": self.metrics.model_dump()})
                    continue

                sc = msg.server_content
                if not sc:
                    continue

                if sc.interrupted:
                    self.metrics.interruptions_handled += 1
                    await self.emit_event({"type": "interrupted"})
                    await self.emit_event({"type": "state", "state": "interrupted"})
                    await self.emit_event({"type": "metrics", "metrics": self.metrics.model_dump()})
                    continue

                if sc.input_transcription and sc.input_transcription.text:
                    chunk_text = sc.input_transcription.text
                    user_transcript_buf.append(chunk_text)
                    if self._turn_start_monotonic is None:
                        self._turn_start_monotonic = time.monotonic()
                        self._first_audio_recorded_for_turn = False
                    await self.emit_event(
                        {"type": "transcript", "speaker": "user", "text": chunk_text, "final": False}
                    )

                if sc.output_transcription and sc.output_transcription.text:
                    await self.emit_event(
                        {
                            "type": "transcript",
                            "speaker": "agent",
                            "text": sc.output_transcription.text,
                            "final": False,
                        }
                    )

                if sc.model_turn and sc.model_turn.parts:
                    if user_transcript_buf:
                        full_user_text = "".join(user_transcript_buf).strip()
                        user_transcript_buf.clear()
                        if full_user_text:
                            self.gate.register_user_utterance(full_user_text)
                            await self.emit_event(
                                {"type": "transcript", "speaker": "user", "text": full_user_text, "final": True}
                            )

                    for part in sc.model_turn.parts:
                        if part.inline_data and part.inline_data.data:
                            if not self._first_audio_recorded_for_turn:
                                self._first_audio_recorded_for_turn = True
                                if self._turn_start_monotonic is not None:
                                    latency_ms = (time.monotonic() - self._turn_start_monotonic) * 1000.0
                                    self.metrics.time_to_first_audio_ms = round(latency_ms, 1)
                                    await self.emit_event({"type": "metrics", "metrics": self.metrics.model_dump()})
                                await self.emit_event({"type": "state", "state": "speaking"})
                            await self.emit_audio(part.inline_data.data)

                if sc.turn_complete:
                    self._turn_start_monotonic = None
                    self._first_audio_recorded_for_turn = False
                    next_state = "confirm" if self.gate.pending is not None else "listening"
                    await self.emit_event({"type": "turn_complete"})
                    await self.emit_event({"type": "state", "state": next_state})

            if go_away_received or not got_any:
                break

    async def send_pcm_audio(self, pcm_bytes: bytes) -> None:
        """Stream raw 16-bit 16 kHz PCM audio chunk to Gemini Live."""
        if not pcm_bytes or self._session is None or self._stop_event.is_set():
            return
        if not self._tool_pending.is_set():
            # Drop mic chunks while waiting for tool_response to avoid Gemini Live policy 1008 errors
            return
        if self._turn_start_monotonic is None:
            self._turn_start_monotonic = time.monotonic()
            self._first_audio_recorded_for_turn = False
        async with self._send_lock:
            if self._session is not None:
                await self._session.send_realtime_input(
                    audio=types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
                )

    async def send_user_text(self, text: str) -> None:
        """Send a text turn (for text round-trips, typed fallback, or confirmation)."""
        cleaned = text.strip()
        if not cleaned or self._session is None or self._stop_event.is_set():
            return
        await self._tool_pending.wait()
        self.gate.register_user_utterance(cleaned)
        self._turn_start_monotonic = time.monotonic()
        self._first_audio_recorded_for_turn = False
        await self.emit_event({"type": "state", "state": "thinking"})
        await self.emit_event({"type": "transcript", "speaker": "user", "text": cleaned, "final": True})
        async with self._send_lock:
            await self._session.send_client_content(
                turns=types.Content(role="user", parts=[types.Part.from_text(text=cleaned)]),
                turn_complete=True,
            )

    async def confirm_from_ui(self, confirmation_id: str) -> None:
        """Confirm a pending write via the UI card and inform Gemini of the verified result."""
        result = await self.executor.execute_confirmed_from_ui(confirmation_id)
        if result is None:
            return
        if self._session is not None:
            status_text = result.get("message") or ("Action succeeded." if result.get("success") else "Action failed.")
            async with self._send_lock:
                await self._session.send_client_content(
                    turns=types.Content(
                        role="user",
                        parts=[
                            types.Part.from_text(
                                text=f"[UI confirmation executed] {status_text}. Inform the owner briefly in their language."
                            )
                        ],
                    ),
                    turn_complete=True,
                )

    async def cancel_from_ui(self, confirmation_id: str | None = None) -> None:
        if self.gate.cancel_pending(confirmation_id):
            await self.emit_event({"type": "confirm_cleared"})
            await self.emit_event({"type": "state", "state": "listening"})
            if self._session is not None:
                async with self._send_lock:
                    await self._session.send_client_content(
                        turns=types.Content(
                            role="user",
                            parts=[types.Part.from_text(text="Cancel, mat karo.")],
                        ),
                        turn_complete=True,
                    )

    async def close(self) -> None:
        self._stop_event.set()
        self._tool_pending.set()
        if self.firebase is not None:
            await self.firebase.record_session_metrics(self.session_id, self.metrics.model_dump())
