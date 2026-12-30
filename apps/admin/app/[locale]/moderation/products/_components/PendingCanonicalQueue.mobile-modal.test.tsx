// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PendingCanonicalQueue } from "./PendingCanonicalQueue";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const list = vi.fn();
const patch = vi.fn();

const t = (key: string) => key;
vi.mock("next-intl", () => ({
  useTranslations: () => t,
}));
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

beforeEach(() => {
  list.mockReset();
  patch.mockReset();
  document.body.innerHTML = "";
});

describe("PendingCanonicalQueue mobile cards and modal", () => {
  it("renders phone cards and opens the shared Modal dialog", async () => {
    list.mockResolvedValue([ITEM]);
    const host = document.createElement("div");
    document.body.appendChild(host);
    const root = createRoot(host);
    await act(async () => {
      root.render(<PendingCanonicalQueue locale="en" />);
      await Promise.resolve();
    });
    for (let i = 0; i < 30; i += 1) {
      if (document.body.querySelector('[data-testid="canonical-queue-cards"]')) break;
      await act(async () => {
        await new Promise((r) => setTimeout(r, 10));
      });
    }
    expect(document.body.querySelector('[data-testid="canonical-queue-cards"]')).not.toBeNull();
    const review = document.body.querySelector(
      '[data-testid="canonical-queue-cards"] button',
    ) as HTMLButtonElement;
    await act(async () => {
      review.click();
    });
    expect(document.body.querySelector('[data-testid="canonical-review-dialog"]')).not.toBeNull();
    expect(
      document.body.querySelector("dialog[open]") ?? document.body.querySelector('[role="dialog"]'),
    ).not.toBeNull();
  });
});
