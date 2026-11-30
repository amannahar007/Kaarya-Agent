"use client";

import { Activity, AlertCircle, Package, RefreshCw } from "lucide-react";
import type { LowStockItem, RecentActionItem } from "@/lib/types";

interface DashboardPanelsProps {
  lowStock: LowStockItem[];
  recentActions: RecentActionItem[];
  onRefresh?: () => void;
  refreshing?: boolean;
}

export function DashboardPanels({
  lowStock,
  recentActions,
  onRefresh,
  refreshing = false,
}: DashboardPanelsProps) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {/* Low Stock Panel */}
      <section
        aria-label="Low stock inventory"
        className="rounded-lg border border-[#272B33] bg-[#17191D] p-4"
      >
        <div className="flex items-center justify-between border-b border-[#272B33] pb-3">
          <div className="flex items-center gap-2">
            <Package className="h-4 w-4 text-amber-500" />
            <h2 className="text-sm font-medium text-[#F2F4F7]">Low Stock Watch</h2>
          </div>
          <span className="font-mono text-xs text-[#9CA3AF]">
            {lowStock.length} flagged
          </span>
        </div>

        <div className="mt-3 space-y-2">
          {lowStock.length === 0 ? (
            <p className="text-sm text-[#6B7280]">
              No low-stock alerts loaded. Ask about an item or connect n8n/Sheets.
            </p>
          ) : (
            lowStock.map((item) => (
              <div
                key={item.sku || item.item}
                className="flex items-center justify-between rounded-md border border-[#272B33] bg-[#131519] px-3 py-2"
              >
                <div>
                  <div className="text-sm font-medium text-[#F2F4F7]">{item.item}</div>
                  <div className="font-mono text-xs text-[#6B7280]">
                    {item.sku} {item.supplier ? `· ${item.supplier}` : ""}
                  </div>
                </div>
                <div className="text-right">
                  <div className="font-mono text-sm font-medium text-amber-400">
                    {item.qty} {item.unit}
                  </div>
                  <div className="font-mono text-[11px] text-[#6B7280]">
                    min {item.reorder_level} {item.unit}
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      {/* Recent Actions Panel (AuditLog) */}
      <section
        aria-label="Recent audit actions"
        className="rounded-lg border border-[#272B33] bg-[#17191D] p-4"
      >
        <div className="flex items-center justify-between border-b border-[#272B33] pb-3">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-amber-500" />
            <h2 className="text-sm font-medium text-[#F2F4F7]">Recent Actions (AuditLog)</h2>
          </div>
          <div className="flex items-center gap-2">
            <span className="font-mono text-xs text-[#9CA3AF]">
              {recentActions.length} logged
            </span>
            {onRefresh && (
              <button
                type="button"
                onClick={onRefresh}
                disabled={refreshing}
                aria-label="Refresh audit log"
                className="inline-flex items-center gap-1 rounded-md border border-[#272B33] bg-[#131519] px-2 py-1 text-xs text-[#9CA3AF] hover:border-[#3A404B] hover:text-[#F2F4F7] disabled:opacity-50"
              >
                <RefreshCw className={`h-3 w-3 ${refreshing ? "animate-spin" : ""}`} />
                Refresh
              </button>
            )}
          </div>
        </div>

        <div className="mt-3 space-y-2">
          {recentActions.length === 0 ? (
            <p className="text-sm text-[#6B7280]">
              No tool actions recorded in this session yet.
            </p>
          ) : (
            recentActions.map((act, idx) => (
              <div
                key={`${act.idempotency_key}-${idx}`}
                className="rounded-md border border-[#272B33] bg-[#131519] px-3 py-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-xs font-medium text-[#F2F4F7]">
                    {act.tool}
                  </span>
                  <div className="flex items-center gap-1.5">
                    {act.duplicate && (
                      <span className="rounded-md border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] text-amber-300">
                        REPLAY SAFE
                      </span>
                    )}
                    <span
                      className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[10px] uppercase ${
                        act.status === "ok"
                          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
                          : act.status === "error"
                            ? "border-red-500/40 bg-red-500/10 text-red-400"
                            : "border-amber-500/40 bg-amber-500/10 text-amber-300"
                      }`}
                    >
                      {act.status === "error" && <AlertCircle className="h-2.5 w-2.5" />}
                      {act.status}
                    </span>
                  </div>
                </div>
                <p className="mt-1 text-xs text-[#9CA3AF]">{act.message}</p>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  );
}
