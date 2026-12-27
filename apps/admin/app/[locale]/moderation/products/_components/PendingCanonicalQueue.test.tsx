// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PendingCanonicalQueue } from "./PendingCanonicalQueue";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const list = vi.fn();
const patch = vi.fn();

const translate = (key: string, values?: Record<string, unknown>) =>
  values ? `${key}:${JSON.stringify(values)}` : key;
vi.mock("next-intl", () => ({ useTranslations: () => translate }));
vi.mock("@vergeo/auth/browser-client-lazy", () => ({ getBrowserClient: vi.fn() }));
vi.mock("@vergeo/ui/src/toast", () => ({ notify: { success: vi.fn() } }));
vi.mock("./api", () => ({
  listPendingCanonicalProducts: () => list(),
  patchCanonicalProductStatus: (...args: unknown[]) => patch(...args),
}));

const ITEM = {
  id: "11111111-1111-1111-1111-111111111111",
  name: "Test Phone",
  slug: "test-phone",
  brand: "Tecno",
  category_id: "22222222-2222-2222-2222-222222222222",
  category_name: "Phones",
  status: "pending_moderation",
  vendor_id: "33333333-3333-3333-3333-333333333333",
  vendor_display_name: "Acme Shop",
  listing_id: null,
  image_urls: ["https://img.example/phone.jpg"],
  price_ngwee: 150000,
  updated_at: "2026-12-24T09:00:00.000Z",
};

async function mount() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<PendingCanonicalQueue locale="en" />);
  });
  return host;
}

function click(el: Element | null) {
  return act(async () => {
    (el as HTMLElement).click();
  });
}

function byText(host: HTMLElement, text: string): HTMLButtonElement | null {
  return Array.from(host.querySelectorAll("button")).find((b) => b.textContent === text) ?? null;
}

beforeEach(() => {
  list.mockReset();
  patch.mockReset();
  document.body.innerHTML = "";
});

describe("PendingCanonicalQueue approval", () => {
  it("has no one-tap approve in the list", async () => {
    list.mockResolvedValue([ITEM]);
    const host = await mount();
    expect(byText(host, "approve")).toBeNull();
    expect(patch).not.toHaveBeenCalled();
  });

  it("shows photo, shop, price and category before approving", async () => {
    list.mockResolvedValue([ITEM]);
    const host = await mount();
    await click(byText(host, "review"));
    const summary = host.querySelector('[data-testid="approval-summary"]');
    expect(summary?.textContent).toContain("Acme Shop");
    expect(summary?.textContent).toContain("Phones");
    expect(summary?.textContent).toContain("1,500");
    expect(host.querySelector('[role="dialog"] img')).not.toBeNull();
    patch.mockResolvedValue({ status: "active" });
    await click(byText(host, "dialog.approve"));
    expect(patch).toHaveBeenCalledWith(ITEM.id, { status: "active", reason: null });
  });

  it("will not approve a product with no photo until the reviewer confirms", async () => {
    list.mockResolvedValue([{ ...ITEM, image_urls: [] }]);
    const host = await mount();
    await click(byText(host, "review"));
    const approve = byText(host, "dialog.approve");
    expect(approve?.disabled).toBe(true);
    await click(approve);
    expect(patch).not.toHaveBeenCalled();
    await click(host.querySelector('[data-testid="approve-without-photo"]'));
    expect(byText(host, "dialog.approve")?.disabled).toBe(false);
  });

  it("sends a save once and keeps the dialog open when the connection drops", async () => {
    list.mockResolvedValue([ITEM]);
    const host = await mount();
    await click(byText(host, "review"));
    patch.mockRejectedValue(new ApiError("network_error", "down", { status: 0 }));
    await click(byText(host, "dialog.approve"));
    // Longer than the old automatic retry waited (400 ms), so a repeat would show here.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 700));
    });
    expect(patch).toHaveBeenCalledTimes(1);
    expect(host.querySelector('[role="dialog"]')).not.toBeNull();
  });
});
