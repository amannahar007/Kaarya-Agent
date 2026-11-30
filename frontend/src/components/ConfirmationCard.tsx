"use client";

import { Check, ShieldAlert, X } from "lucide-react";
import type { PendingConfirmation } from "@/lib/types";

interface ConfirmationCardProps {
  pending: PendingConfirmation | null;
  onConfirm: (confirmationId: string) => void;
  onCancel: (confirmationId: string) => void;
}

const TOOL_TITLES: Record<string, string> = {
  add_credit_entry: "Confirm Ledger Entry",
  create_reorder: "Confirm Supplier Reorder",
  create_order: "Confirm New Order",
  update_order_status: "Confirm Order Status",
  delete_order: "Confirm Order Deletion",
  notify_delayed_supplier: "Confirm Supplier Email",
};

export function ConfirmationCard({ pending, onConfirm, onCancel }: ConfirmationCardProps) {
  if (!pending) return null;

  const isCredit = pending.tool === "add_credit_entry";
  const isReorder = pending.tool === "create_reorder";
  const customer = String(pending.args.customer ?? "");
  const amount = pending.args.amount !== undefined ? Number(pending.args.amount) : null;
  const entryType = String(pending.args.entry_type ?? "");
  const note = String(pending.args.note ?? "");
  const item = String(pending.args.item ?? "");
  const qty = pending.args.qty !== undefined ? Number(pending.args.qty) : null;
  const genericEntries = Object.entries(pending.args).filter(([, v]) => v !== undefined && v !== null && v !== "");

  return (
    <section
      aria-label="Pending write confirmation"
      data-testid="confirmation-card"
      className="rounded-lg border border-amber-500/50 bg-[#1B1813] p-4"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2 text-amber-400">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          <h2 className="text-sm font-semibold uppercase tracking-wide">
            {TOOL_TITLES[pending.tool] ?? `Confirm ${pending.tool}`}
          </h2>
        </div>
        <span className="font-mono text-[11px] text-[#9CA3AF]">
          {pending.idempotency_key}
        </span>
      </div>

      <p className="mt-2 text-sm font-medium text-[#F2F4F7]">{pending.summary}</p>

      <dl className="mt-3 grid grid-cols-2 gap-2 rounded-md border border-[#2D2820] bg-[#141310] p-3 text-xs">
        {isCredit ? (
          <>
            <div>
              <dt className="text-[#9CA3AF]">Customer</dt>
              <dd className="mt-0.5 font-medium text-[#F2F4F7]">{customer}</dd>
            </div>
            <div>
              <dt className="text-[#9CA3AF]">Amount</dt>
              <dd className="mt-0.5 font-mono font-medium text-amber-400">
                Rs {amount !== null ? amount.toFixed(2) : "0.00"}
              </dd>
            </div>
            <div>
              <dt className="text-[#9CA3AF]">Entry Type</dt>
              <dd className="mt-0.5 font-mono text-[#D1D5DB]">{entryType}</dd>
            </div>
            <div>
              <dt className="text-[#9CA3AF]">Note</dt>
              <dd className="mt-0.5 text-[#D1D5DB]">{note || "None"}</dd>
            </div>
          </>
        ) : isReorder ? (
          <>
            <div>
              <dt className="text-[#9CA3AF]">Item</dt>
              <dd className="mt-0.5 font-medium text-[#F2F4F7]">{item}</dd>
            </div>
            <div>
              <dt className="text-[#9CA3AF]">Quantity</dt>
              <dd className="mt-0.5 font-mono font-medium text-amber-400">{qty}</dd>
            </div>
          </>
        ) : genericEntries.length > 0 ? (
          genericEntries.map(([k, v]) => (
            <div key={k}>
              <dt className="text-[#9CA3AF]">{k}</dt>
              <dd className="mt-0.5 font-mono text-[#F2F4F7]">{String(v)}</dd>
            </div>
          ))
        ) : (
          <div className="col-span-2 text-[#9CA3AF]">Requires owner confirmation before execution.</div>
        )}
      </dl>

      <div className="mt-4 flex gap-3">
        <button
          type="button"
          onClick={() => onConfirm(pending.confirmation_id)}
          className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-md bg-amber-600 px-3 py-2 text-sm font-medium text-[#111215] hover:bg-amber-500"
        >
          <Check className="h-4 w-4" />
          Confirm Write
        </button>
        <button
          type="button"
          onClick={() => onCancel(pending.confirmation_id)}
          className="inline-flex items-center justify-center gap-1.5 rounded-md border border-[#2F343E] bg-[#1A1D22] px-3 py-2 text-sm font-medium text-[#D1D5DB] hover:border-[#444B59]"
        >
          <X className="h-4 w-4" />
          Cancel
        </button>
      </div>
    </section>
  );
}
