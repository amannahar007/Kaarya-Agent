import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConfirmationCard } from "@/components/ConfirmationCard";
import { DashboardPanels } from "@/components/DashboardPanels";
import { VoiceOrb } from "@/components/VoiceOrb";
import type { PendingConfirmation } from "@/lib/types";

describe("ConfirmationCard", () => {
  it("renders nothing when no confirmation is pending", () => {
    const { container } = render(
      <ConfirmationCard pending={null} onConfirm={vi.fn()} onCancel={vi.fn()} />
    );
    expect(container.firstChild).toBeNull();
  });

  it("renders credit details and invokes confirm and cancel callbacks", () => {
    const pending: PendingConfirmation = {
      confirmation_id: "sess1-t3-deadbeef",
      tool: "add_credit_entry",
      args: {
        customer: "Sharma ji",
        amount: 450,
        entry_type: "credit_given",
        note: "atta, chini",
      },
      summary: "Sharma ji: Rs 450 udhaar (credit) [atta, chini]",
      idempotency_key: "sess1-t3-deadbeef",
      turn_id: 3,
    };
    const onConfirm = vi.fn();
    const onCancel = vi.fn();

    render(
      <ConfirmationCard pending={pending} onConfirm={onConfirm} onCancel={onCancel} />
    );

    expect(screen.getByText("Sharma ji")).toBeInTheDocument();
    expect(screen.getByText("Rs 450.00")).toBeInTheDocument();
    expect(screen.getByText("credit_given")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Confirm Write/i }));
    expect(onConfirm).toHaveBeenCalledWith("sess1-t3-deadbeef");

    fireEvent.click(screen.getByRole("button", { name: /Cancel/i }));
    expect(onCancel).toHaveBeenCalledWith("sess1-t3-deadbeef");
  });

  it("renders warehouse order confirmation fields cleanly", () => {
    const pending: PendingConfirmation = {
      confirmation_id: "sess2-t1-1234",
      tool: "create_order",
      args: {
        order_ref: "ORD-2001",
        customer_name: "Sharma Logistics",
        item: "Cartons",
        quantity: 25,
      },
      summary: "Create order ORD-2001: 25 x Cartons for Sharma Logistics",
      idempotency_key: "sess2-t1-1234",
      turn_id: 1,
    };
    render(<ConfirmationCard pending={pending} onConfirm={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.getByText("Confirm New Order")).toBeInTheDocument();
    expect(screen.getByText("ORD-2001")).toBeInTheDocument();
    expect(screen.getByText("Sharma Logistics")).toBeInTheDocument();
  });
});

describe("VoiceOrb", () => {
  it("renders real state badges and triggers session and mute buttons without pill styling", () => {
    const onToggleSession = vi.fn();
    const onToggleMute = vi.fn();

    render(
      <VoiceOrb
        state="interrupted"
        connected={true}
        muted={false}
        activeTool={null}
        inputLevel={0.1}
        outputLevel={0}
        onToggleSession={onToggleSession}
        onToggleMute={onToggleMute}
      />
    );

    expect(screen.getByTestId("orb-state-badge")).toHaveTextContent("Interrupted");
    const stopBtn = screen.getByRole("button", { name: /Stop Session/i });
    const muteBtn = screen.getByRole("button", { name: /Mute/i });
    expect(stopBtn.className).not.toContain("rounded-full");
    expect(muteBtn.className).not.toContain("rounded-full");

    fireEvent.click(stopBtn);
    expect(onToggleSession).toHaveBeenCalledTimes(1);
    fireEvent.click(muteBtn);
    expect(onToggleMute).toHaveBeenCalledTimes(1);
  });
});

describe("DashboardPanels", () => {
  it("renders low stock alerts, replay-safe badge, and refresh button", () => {
    const onRefresh = vi.fn();
    render(
      <DashboardPanels
        lowStock={[
          {
            sku: "SKU001",
            item: "Sugar",
            qty: 12,
            unit: "kg",
            reorder_level: 20,
            low_stock: true,
            supplier: "Agarwal Traders",
          },
        ]}
        recentActions={[
          {
            timestamp: "2026-11-30T10:00:00Z",
            idempotency_key: "sess1-t2-abc",
            session_id: "sess1",
            tool: "add_credit_entry",
            args: { customer: "Sharma ji", amount: 450 },
            status: "ok",
            message: "Recorded credit of Rs 450 for Sharma ji.",
            duplicate: true,
          },
        ]}
        onRefresh={onRefresh}
      />
    );

    expect(screen.getByText("Sugar")).toBeInTheDocument();
    expect(screen.getByText("12 kg")).toBeInTheDocument();
    expect(screen.getByText("REPLAY SAFE")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Refresh audit log/i }));
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });
});
