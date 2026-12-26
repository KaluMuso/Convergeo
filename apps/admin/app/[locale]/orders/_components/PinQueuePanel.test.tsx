// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PinQueuePanel } from "./PinQueuePanel";

const request = vi.fn();
const translate = (key: string, values?: Record<string, unknown>) =>
  values ? `${key}:${JSON.stringify(values)}` : key;
vi.mock("next-intl", () => ({ useTranslations: () => translate }));
const permissions = vi.hoisted(() => ({ unrestricted: true }));
vi.mock("../../../../lib/roles-api", () => ({ useAdminPermissions: () => permissions }));
vi.mock("./api", () => ({
  ordersApi: { request: (...args: unknown[]) => request(...args) },
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const WRONG = {
  order_id: "30303030-3030-3030-3030-303030303030",
  vendor_id: "40404040-4040-4040-4040-404040404040",
  reason: "wrong_tries_limit",
  admin_review_at: "2026-12-24T09:00:00.000Z",
  total_failed_attempts: 15,
};
const OLD = {
  ...WRONG,
  order_id: "50505050-5050-5050-5050-505050505050",
  reason: "shipped_7_days",
  admin_review_at: null,
  total_failed_attempts: 0,
};

async function mount() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => {
    createRoot(host).render(<PinQueuePanel locale="en" />);
  });
  return host;
}

describe("PinQueuePanel", () => {
  beforeEach(() => {
    request.mockReset();
    permissions.unrestricted = true;
    document.body.innerHTML = "";
  });

  it("lists each held order with its reason and a link", async () => {
    request.mockResolvedValue({ orders: [WRONG, OLD] });
    const host = await mount();
    expect(request).toHaveBeenCalledWith("/admin/dispatch/pin-queue");
    expect(host.textContent).toContain('wrongTries:{"count":15}');
    expect(host.textContent).toContain("shippedSevenDays");
    expect(host.querySelector("a")?.getAttribute("href")).toBe(`/en/orders/${WRONG.order_id}`);
    expect(host.querySelector('[data-testid="pin-queue-has-more"]')).toBeNull();
  });

  it("says when the list is full", async () => {
    const orders = Array.from({ length: 200 }, (_, i) => ({
      ...OLD,
      order_id: `${i}-${OLD.order_id}`,
    }));
    request.mockResolvedValue({ orders });
    const host = await mount();
    expect(host.querySelector('[data-testid="pin-queue-has-more"]')).not.toBeNull();
  });

  it.each([
    ["nothing is held or PINs are off", () => request.mockResolvedValue({ orders: [] })],
    [
      "this admin may not settle them",
      () => request.mockRejectedValue(new ApiError("forbidden", "No", { status: 403 })),
    ],
    [
      "the API has no delivery PINs yet",
      () => request.mockRejectedValue(new ApiError("not_found", "No", { status: 404 })),
    ],
  ])("shows nothing when %s", async (_name, arrange) => {
    arrange();
    const host = await mount();
    expect(host.innerHTML).toBe("");
  });

  it("asks the API for nothing when the login is not a full admin", async () => {
    permissions.unrestricted = false;
    const host = await mount();
    expect(request).not.toHaveBeenCalled();
    expect(host.innerHTML).toBe("");
  });

  it("shows a load failure instead of hiding it", async () => {
    request.mockRejectedValue(new ApiError("boom", "Server error", { status: 500 }));
    const host = await mount();
    expect(host.querySelector('[data-testid="admin-load-error"]')).not.toBeNull();
  });
});
