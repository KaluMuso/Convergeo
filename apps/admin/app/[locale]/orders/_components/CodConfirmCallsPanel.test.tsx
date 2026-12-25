// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CodConfirmCallsPanel } from "./CodConfirmCallsPanel";

const request = vi.fn();

// One stable translator, like next-intl's: a new function per render would re-run the load effect.
const translate = (key: string, values?: Record<string, unknown>) =>
  values ? `${key}:${JSON.stringify(values)}` : key;
vi.mock("next-intl", () => ({ useTranslations: () => translate }));
vi.mock("./api", () => ({ ordersApi: { request: (...args: unknown[]) => request(...args) } }));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const ROW = {
  order_id: "30303030-3030-3030-3030-303030303030",
  order_status: "confirmed",
  total_ngwee: 25_000,
  vendor_display_name: "Chitenge House",
  placed_at: "2026-12-24T09:00:00.000Z",
};

async function mount() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<CodConfirmCallsPanel locale="en" />);
  });
  return host;
}

describe("CodConfirmCallsPanel", () => {
  beforeEach(() => {
    request.mockReset();
    document.body.innerHTML = "";
  });

  it("lists the waiting orders with a link to open each one", async () => {
    request.mockResolvedValue({ items: [ROW], has_more: false });
    const host = await mount();
    expect(request).toHaveBeenCalledWith("/admin/boards/cod-confirm-calls");
    expect(host.querySelector('[data-testid="cod-confirm-calls"]')).not.toBeNull();
    expect(host.textContent).toContain("Chitenge House");
    expect(host.querySelector("a")?.getAttribute("href")).toBe(`/en/orders/${ROW.order_id}`);
    expect(host.querySelector('[data-testid="cod-confirm-calls-has-more"]')).toBeNull();
  });

  it("says when more orders are waiting than the page shows", async () => {
    request.mockResolvedValue({ items: [ROW], has_more: true });
    const host = await mount();
    expect(host.querySelector('[data-testid="cod-confirm-calls-has-more"]')).not.toBeNull();
  });

  it("shows nothing when no order is waiting", async () => {
    request.mockResolvedValue({ items: [], has_more: false });
    const host = await mount();
    expect(host.innerHTML).toBe("");
  });

  it("shows nothing to an admin who may not confirm calls", async () => {
    request.mockRejectedValue(
      new ApiError("forbidden", "Insufficient admin permissions", { status: 403 }),
    );
    const host = await mount();
    expect(host.innerHTML).toBe("");
  });

  it("shows a load failure with a retry instead of hiding it", async () => {
    request.mockRejectedValue(new ApiError("boom", "Server error", { status: 500 }));
    const host = await mount();
    expect(host.querySelector('[data-testid="admin-load-error"]')).not.toBeNull();
  });
});
