export type VoiceOrbState =
  | "idle"
  | "connecting"
  | "listening"
  | "thinking"
  | "tool-running"
  | "speaking"
  | "interrupted"
  | "confirm"
  | "error";

export interface TranscriptEntry {
  id: string;
  speaker: "user" | "agent";
  text: string;
  final: boolean;
  timestamp: string;
}

export interface PendingConfirmation {
  confirmation_id: string;
  tool: "add_credit_entry" | "create_reorder";
  args: Record<string, unknown>;
  summary: string;
  idempotency_key: string;
  turn_id: number;
}

export interface LowStockItem {
  sku: string;
  item: string;
  qty: number;
  unit: string;
  reorder_level: number;
  low_stock: boolean;
  supplier?: string;
}

export interface RecentActionItem {
  timestamp: string;
  idempotency_key: string;
  session_id: string;
  tool: string;
  args: Record<string, unknown>;
  status: string;
  message: string;
  duplicate?: boolean;
}

export interface SessionMetrics {
  session_id: string;
  time_to_first_audio_ms: number | null;
  tool_calls_total: number;
  tool_calls_succeeded: number;
  interruptions_handled: number;
  reconnects: number;
}

export interface VoiceAppState {
  orbState: VoiceOrbState;
  connected: boolean;
  muted: boolean;
  sessionId: string | null;
  activeTool: string | null;
  errorMessage: string | null;
  transcripts: TranscriptEntry[];
  pendingConfirmation: PendingConfirmation | null;
  metrics: SessionMetrics | null;
  lowStock: LowStockItem[];
  recentActions: RecentActionItem[];
  inputLevel: number;
  outputLevel: number;
}
