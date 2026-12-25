// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { RefundsOwedBoard } from "./RefundsOwedBoard";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string, values?: Record<string, unknown>) =>
    values && "h" in values ? `${key}:${String(values.h)}h${String(values.m)}m` : key;
  return { useTranslations: () => t };
});
vi.mock("../../_components/api", () => ({
  ordersApi: { request: (...args: unknown[]) => request(...args) },
}));

async function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<RefundsOwedBoard locale="en" />);
  });
}

const row = {
  order_id: "c2000000-0000-0000-0000-000000000001",
  vendor_name: "Chanda Electronics",
  cancelled_at: "2026-12-24T08:00:00Z",
  due_at: "2026-12-25T08:00:00Z",
  hours_left: 5.5,
  overdue: false,
  refund_started: false,
};

beforeEach(() => {
  request.mockReset();
  document.body.innerHTML = "";
});

describe("RefundsOwedBoard", () => {
  it("shows the time left and has no money controls", async () => {
    request.mockResolvedValue({ promise_hours: 24, items: [row] });
    await mount();
    expect(document.body.textContent).toContain("Chanda Electronics");
    expect(document.querySelector('[data-testid="refunds-owed-time"]')?.textContent).toBe(
      "left:5h30m",
    );
    expect(document.querySelector("button")).toBeNull();
    expect(request).toHaveBeenCalledWith("/admin/boards/refunds-owed");
  });

  it("marks late rows and started refunds", async () => {
    request.mockResolvedValue({
      promise_hours: 24,
      items: [{ ...row, hours_left: -2.25, overdue: true, refund_started: true }],
    });
    await mount();
    const time = document.querySelector('[data-testid="refunds-owed-time"]');
    expect(time?.textContent).toBe("late:2h15m");
    expect(time?.className).toContain("text-danger");
    expect(document.body.textContent).toContain("refundStarted");
  });

  it("flags a cut-off list and a part-released order", async () => {
    request.mockResolvedValue({
      promise_hours: 24,
      has_more: true,
      items: [{ ...row, released_to_shop: true }],
    });
    await mount();
    expect(document.body.textContent).toContain("cutOff");
    expect(document.body.textContent).toContain("releasedToShop");
  });

  it("shows an empty state with the by-hand warning", async () => {
    request.mockResolvedValue({ promise_hours: 24, items: [] });
    await mount();
    expect(document.body.textContent).toContain("empty");
    expect(document.body.textContent).toContain("byHandNote");
    expect(document.querySelector('[data-testid="refunds-owed-row"]')).toBeNull();
  });

  it("shows an error when loading fails", async () => {
    request.mockRejectedValue(new ApiError("boom", "Server error", { status: 500 }));
    await mount();
    expect(document.body.textContent).toContain("error");
  });
});
