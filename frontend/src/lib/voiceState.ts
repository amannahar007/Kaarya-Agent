import type {
  LowStockItem,
  PendingConfirmation,
  RecentActionItem,
  SessionMetrics,
  TranscriptEntry,
  VoiceAppState,
  VoiceOrbState,
} from "./types";

export const initialVoiceState: VoiceAppState = {
  orbState: "idle",
  connected: false,
  muted: false,
  sessionId: null,
  activeTool: null,
  errorMessage: null,
  transcripts: [],
  pendingConfirmation: null,
  metrics: null,
  lowStock: [],
  recentActions: [],
  inputLevel: 0,
  outputLevel: 0,
};

export type VoiceAction =
  | { type: "CONNECT_START" }
  | { type: "SESSION_READY"; sessionId: string }
  | { type: "RECONNECTING"; attempt: number }
  | { type: "DISCONNECTED"; preserveError?: boolean }
  | { type: "SET_MUTED"; muted: boolean }
  | { type: "SET_LEVELS"; inputLevel?: number; outputLevel?: number }
  | { type: "SERVER_STATE"; state: VoiceOrbState; tool?: string }
  | { type: "INTERRUPTED" }
  | { type: "TRANSCRIPT"; speaker: "user" | "agent"; text: string; final: boolean }
  | { type: "CONFIRM_PENDING"; pending: PendingConfirmation }
  | { type: "CONFIRM_CLEARED" }
  | {
      type: "TOOL_RESULT";
      tool: string;
      args?: Record<string, unknown>;
      result: {
        success?: boolean;
        status?: string;
        message?: string;
        data?: Record<string, unknown>;
        duplicate?: boolean;
      };
    }
  | { type: "METRICS"; metrics: SessionMetrics }
  | { type: "DASHBOARD_LOADED"; lowStock: LowStockItem[]; recentActions: RecentActionItem[] }
  | { type: "ERROR"; message: string };

export function joinTranscriptChunks(prev: string, next: string): string {
  if (!prev) return next;
  if (!next) return prev;
  const endsWithSpace = /\s$/.test(prev);
  const startsWithSpace = /^\s/.test(next);
  if (endsWithSpace || startsWithSpace) {
    return `${prev}${next}`;
  }
  const endsSentence = /[.!?,:]$/.test(prev);
  const lowerToUpper = /[a-z]$/.test(prev) && /^[A-Z]/.test(next);
  if ((endsSentence && /^[A-Za-z0-9\u0900-\u097F]/.test(next)) || lowerToUpper) {
    return `${prev} ${next}`;
  }
  return `${prev}${next}`;
}

function upsertTranscript(
  list: TranscriptEntry[],
  speaker: "user" | "agent",
  text: string,
  final: boolean
): TranscriptEntry[] {
  const cleaned = text;
  if (!cleaned.trim()) return list;
  const last = list[list.length - 1];
  const now = new Date().toISOString();

  if (last && last.speaker === speaker && !last.final) {
    const updated: TranscriptEntry = {
      ...last,
      text: final ? cleaned : joinTranscriptChunks(last.text, cleaned),
      final,
      timestamp: now,
    };
    return [...list.slice(0, -1), updated];
  }

  const nextEntry: TranscriptEntry = {
    id: `${speaker}-${list.length + 1}-${Date.now()}`,
    speaker,
    text: cleaned,
    final,
    timestamp: now,
  };
  return [...list.slice(-39), nextEntry];
}

export function voiceReducer(state: VoiceAppState, action: VoiceAction): VoiceAppState {
  switch (action.type) {
    case "CONNECT_START":
      return {
        ...state,
        orbState: "connecting",
        errorMessage: null,
        pendingConfirmation: null,
      };

    case "SESSION_READY":
      return {
        ...state,
        connected: true,
        orbState: "listening",
        sessionId: action.sessionId,
        errorMessage: null,
      };

    case "RECONNECTING":
      return {
        ...state,
        connected: false,
        orbState: "connecting",
        errorMessage: `Reconnecting (attempt ${action.attempt})...`,
      };

    case "DISCONNECTED":
      return {
        ...state,
        connected: false,
        orbState: action.preserveError && state.errorMessage ? "error" : "idle",
        activeTool: null,
        pendingConfirmation: null,
        inputLevel: 0,
        outputLevel: 0,
      };

    case "SET_MUTED":
      return {
        ...state,
        muted: action.muted,
        inputLevel: action.muted ? 0 : state.inputLevel,
      };

    case "SET_LEVELS":
      return {
        ...state,
        inputLevel: action.inputLevel ?? state.inputLevel,
        outputLevel: action.outputLevel ?? state.outputLevel,
      };

    case "SERVER_STATE":
      return {
        ...state,
        orbState: action.state,
        activeTool: action.state === "tool-running" ? action.tool ?? state.activeTool : null,
      };

    case "INTERRUPTED":
      return {
        ...state,
        orbState: "interrupted",
        outputLevel: 0,
      };

    case "TRANSCRIPT":
      return {
        ...state,
        transcripts: upsertTranscript(state.transcripts, action.speaker, action.text, action.final),
      };

    case "CONFIRM_PENDING":
      return {
        ...state,
        orbState: "confirm",
        pendingConfirmation: action.pending,
      };

    case "CONFIRM_CLEARED":
      return {
        ...state,
        pendingConfirmation: null,
        orbState: state.connected ? "listening" : "idle",
      };

    case "TOOL_RESULT": {
      const nextLowStock = [...state.lowStock];
      const data = action.result.data;
      if (action.tool === "check_stock" && action.result.status === "ok" && data) {
        const sku = String(data.sku ?? data.item ?? "");
        const idx = nextLowStock.findIndex((i) => i.sku === sku || i.item === data.item);
        const itemObj: LowStockItem = {
          sku,
          item: String(data.item ?? ""),
          qty: Number(data.qty ?? 0),
          unit: String(data.unit ?? ""),
          reorder_level: Number(data.reorder_level ?? 0),
          low_stock: Boolean(data.low_stock),
          supplier: data.supplier ? String(data.supplier) : undefined,
        };
        if (itemObj.low_stock) {
          if (idx >= 0) nextLowStock[idx] = itemObj;
          else nextLowStock.unshift(itemObj);
        } else if (idx >= 0) {
          nextLowStock.splice(idx, 1);
        }
      }

      const newAction: RecentActionItem = {
        timestamp: new Date().toISOString(),
        idempotency_key: `ui-${Date.now()}`,
        session_id: state.sessionId ?? "local",
        tool: action.tool,
        args: action.args ?? {},
        status: String(action.result.status ?? (action.result.success ? "ok" : "error")),
        message: String(action.result.message ?? ""),
        duplicate: Boolean(action.result.duplicate),
      };

      return {
        ...state,
        activeTool: null,
        lowStock: nextLowStock,
        recentActions: [newAction, ...state.recentActions].slice(0, 15),
      };
    }

    case "METRICS":
      return {
        ...state,
        metrics: action.metrics,
      };

    case "DASHBOARD_LOADED":
      return {
        ...state,
        lowStock: action.lowStock,
        recentActions: action.recentActions,
      };

    case "ERROR":
      return {
        ...state,
        orbState: "error",
        errorMessage: action.message,
      };

    default:
      return state;
  }
}
