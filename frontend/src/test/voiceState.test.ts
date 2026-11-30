import { describe, expect, it } from "vitest";
import { initialVoiceState, joinTranscriptChunks, voiceReducer } from "@/lib/voiceState";
import type { PendingConfirmation } from "@/lib/types";

describe("voiceReducer state machine", () => {
  it("transitions through connect -> ready -> tool -> speaking -> interrupted -> idle", () => {
    let state = voiceReducer(initialVoiceState, { type: "CONNECT_START" });
    expect(state.orbState).toBe("connecting");

    state = voiceReducer(state, { type: "SESSION_READY", sessionId: "sess-1" });
    expect(state.connected).toBe(true);
    expect(state.orbState).toBe("listening");

    state = voiceReducer(state, {
      type: "SERVER_STATE",
      state: "tool-running",
      tool: "check_stock",
    });
    expect(state.orbState).toBe("tool-running");
    expect(state.activeTool).toBe("check_stock");

    state = voiceReducer(state, {
      type: "TOOL_RESULT",
      tool: "check_stock",
      args: { item: "cheeni" },
      result: {
        success: true,
        status: "ok",
        message: "Sugar: 12 kg in stock (low).",
        data: {
          sku: "SKU001",
          item: "Sugar",
          qty: 12,
          unit: "kg",
          reorder_level: 20,
          low_stock: true,
        },
      },
    });
    expect(state.lowStock).toHaveLength(1);
    expect(state.lowStock[0].item).toBe("Sugar");
    expect(state.recentActions).toHaveLength(1);

    state = voiceReducer(state, { type: "SET_LEVELS", outputLevel: 0.4 });
    state = voiceReducer(state, { type: "SERVER_STATE", state: "speaking" });
    expect(state.orbState).toBe("speaking");

    state = voiceReducer(state, { type: "INTERRUPTED" });
    expect(state.orbState).toBe("interrupted");
    expect(state.outputLevel).toBe(0);

    state = voiceReducer(state, { type: "DISCONNECTED" });
    expect(state.connected).toBe(false);
    expect(state.orbState).toBe("idle");
    expect(state.inputLevel).toBe(0);
    expect(state.outputLevel).toBe(0);
  });

  it("handles confirmation pending and clearing", () => {
    const pending: PendingConfirmation = {
      confirmation_id: "sess-1-t2-ab12cd34",
      tool: "add_credit_entry",
      args: {
        customer: "Sharma ji",
        amount: 450,
        entry_type: "credit_given",
        note: "atta",
      },
      summary: "Sharma ji: Rs 450 udhaar (credit) [atta]",
      idempotency_key: "sess-1-t2-ab12cd34",
      turn_id: 2,
    };

    let state = voiceReducer(initialVoiceState, {
      type: "SESSION_READY",
      sessionId: "sess-1",
    });
    state = voiceReducer(state, { type: "CONFIRM_PENDING", pending });
    expect(state.orbState).toBe("confirm");
    expect(state.pendingConfirmation?.confirmation_id).toBe(pending.confirmation_id);

    state = voiceReducer(state, { type: "CONFIRM_CLEARED" });
    expect(state.pendingConfirmation).toBeNull();
    expect(state.orbState).toBe("listening");
  });

  it("records error state cleanly", () => {
    const state = voiceReducer(initialVoiceState, {
      type: "ERROR",
      message: "Microphone permission denied",
    });
    expect(state.orbState).toBe("error");
    expect(state.errorMessage).toBe("Microphone permission denied");

    const afterDisconnect = voiceReducer(state, {
      type: "DISCONNECTED",
      preserveError: true,
    });
    expect(afterDisconnect.orbState).toBe("error");
    expect(afterDisconnect.errorMessage).toBe("Microphone permission denied");
  });

  it("handles reconnecting state and smart transcript chunk spacing", () => {
    const reconnecting = voiceReducer(initialVoiceState, {
      type: "RECONNECTING",
      attempt: 2,
    });
    expect(reconnecting.orbState).toBe("connecting");
    expect(reconnecting.errorMessage).toContain("Reconnecting (attempt 2)");

    expect(joinTranscriptChunks("Ek second, check kar raha", "Cheeni 12 kg bachi hai.")).toBe(
      "Ek second, check kar raha Cheeni 12 kg bachi hai."
    );
    expect(joinTranscriptChunks("ho gaya hai.", "Aur kuch?")).toBe(
      "ho gaya hai. Aur kuch?"
    );
    expect(joinTranscriptChunks("Sha", "rma")).toBe("Sharma");
  });
});
