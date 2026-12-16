// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { NextIntlClientProvider } from "next-intl";
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import admin from "../../../../../../packages/i18n/messages/en/admin.json";

const queue = vi.fn();

vi.mock("./customer-clip-api", () => ({
  adminCustomerClipsApi: {
    queue: (...args: unknown[]) => queue(...args),
  },
}));
vi.mock("next/link", () => ({
  default: ({ children, href }: { children: React.ReactNode; href: string }) => (
    <a href={href}>{children}</a>
  ),
}));

import { CustomerClipQueue } from "./CustomerClipQueue";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

describe("CustomerClipQueue", () => {
  let container: HTMLDivElement;
  let root: Root | null;

  beforeEach(() => {
    queue.mockReset();
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(() => {
    act(() => {
      root?.unmount();
    });
    container.remove();
    root = null;
  });

  async function renderQueue() {
    await act(async () => {
      root?.render(
        <NextIntlClientProvider locale="en" messages={{ admin }} timeZone="UTC">
          <CustomerClipQueue locale="en" />
        </NextIntlClientProvider>,
      );
      await Promise.resolve();
    });
  }

  it("shows the empty state when the queue is clear", async () => {
    queue.mockResolvedValueOnce({ items: [] });
    await renderQueue();
    await vi.waitFor(() =>
      expect(container.querySelector('[data-testid="admin-customer-clips-empty"]')).not.toBeNull(),
    );
  });

  it("shows a permission-denied panel on 403", async () => {
    queue.mockRejectedValueOnce(new ApiError("forbidden", "forbidden", { status: 403 }));
    await renderQueue();
    await vi.waitFor(() =>
      expect(container.querySelector('[data-testid="admin-permission-denied"]')).not.toBeNull(),
    );
  });

  it("shows a retryable error on other failures", async () => {
    queue.mockRejectedValueOnce(new Error("network"));
    await renderQueue();
    await vi.waitFor(() =>
      expect(container.querySelector('[data-testid="admin-load-error"]')).not.toBeNull(),
    );
  });

  it("lists pending clips when data returns", async () => {
    queue.mockResolvedValueOnce({
      items: [
        {
          clip_id: "cc-1",
          user_id: "user-1",
          author_label: "Amina",
          status: "pending",
          caption: "Real colour",
          poster_url: null,
          duration_s: 12,
          created_at: null,
          age_hours: 2,
          sla_breached: false,
          strike_count: 0,
          media_ready: true,
        },
      ],
    });
    await renderQueue();
    await vi.waitFor(() =>
      expect(container.querySelector('[data-testid="admin-customer-clips-queue"]')).not.toBeNull(),
    );
    expect(container.textContent).toContain("Amina");
  });
});
