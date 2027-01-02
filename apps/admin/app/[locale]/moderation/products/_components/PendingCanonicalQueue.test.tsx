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
vi.mock("next-intl", () => ({ useTranslations: () => translate as typeof translate }));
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

async function mount(queue: (typeof ITEM)[] = [ITEM]) {
  list.mockResolvedValue(queue);
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<PendingCanonicalQueue locale="en" />);
  });
  await act(async () => {
    await Promise.resolve();
  });
  for (let attempt = 0; attempt < 30; attempt += 1) {
    if (
      host.querySelector('[data-testid="canonical-queue-cards"]') ||
      host.querySelector('[data-testid="canonical-queue-table-shell"] table')
    ) {
      break;
    }
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10));
    });
  }
  return host;
}

function click(el: Element | null) {
  return act(async () => {
    (el as HTMLElement).click();
  });
}

function byText(scope: ParentNode, text: string): HTMLButtonElement | null {
  return Array.from(scope.querySelectorAll("button")).find((b) => b.textContent === text) ?? null;
}

function dialogScope(): ParentNode {
  return document.body.querySelector('[data-testid="canonical-review-dialog"]') ?? document.body;
}

beforeEach(() => {
  list.mockReset();
  patch.mockReset();
  document.body.innerHTML = "";
});

describe("PendingCanonicalQueue approval", () => {
  it("has no one-tap approve in the list", async () => {
    const host = await mount();
    expect(byText(host, "approve")).toBeNull();
    expect(patch).not.toHaveBeenCalled();
  });

  it("shows photo, shop, price and category before approving", async () => {
    const host = await mount();
    const openReview =
      host.querySelector('[data-testid="canonical-queue-cards"] button') ?? byText(host, "review");
    await click(openReview);
    const modal = dialogScope();
    const summary = modal.querySelector('[data-testid="approval-summary"]');
    expect(summary?.textContent).toContain("Acme Shop");
    expect(summary?.textContent).toContain("Phones");
    expect(summary?.textContent).toContain("1,500");
    expect(modal.querySelector("img")).not.toBeNull();
    patch.mockResolvedValue({ status: "active" });
    await click(byText(modal, "dialog.approve"));
    expect(patch).toHaveBeenCalledWith(ITEM.id, { status: "active", reason: null });
  });

  it("will not approve a product with no photo until the reviewer confirms", async () => {
    const host = await mount([{ ...ITEM, image_urls: [] }]);
    const openReview =
      host.querySelector('[data-testid="canonical-queue-cards"] button') ?? byText(host, "review");
    await click(openReview);
    const modal = dialogScope();
    const approve = byText(modal, "dialog.approve");
    expect(approve?.disabled).toBe(true);
    await click(approve);
    expect(patch).not.toHaveBeenCalled();
    await click(modal.querySelector('[data-testid="approve-without-photo"]'));
    expect(byText(modal, "dialog.approve")?.disabled).toBe(false);
  });

  it("sends a save once and keeps the dialog open when the connection drops", async () => {
    const host = await mount();
    const openReview =
      host.querySelector('[data-testid="canonical-queue-cards"] button') ?? byText(host, "review");
    await click(openReview);
    patch.mockRejectedValue(new ApiError("network_error", "down", { status: 0 }));
    await click(byText(dialogScope(), "dialog.approve"));
    // Longer than the old automatic retry waited (400 ms), so a repeat would show here.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 700));
    });
    expect(patch).toHaveBeenCalledTimes(1);
    expect(document.body.querySelector('[data-testid="canonical-review-dialog"]')).not.toBeNull();
  });
});
