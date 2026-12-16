// @vitest-environment jsdom
import { NextIntlClientProvider } from "next-intl";
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import admin from "../../../../../../packages/i18n/messages/en/admin.json";

const costSummary = vi.fn();

vi.mock("./customer-clip-api", () => ({
  adminCustomerClipsApi: {
    costSummary: (...args: unknown[]) => costSummary(...args),
  },
}));

import { CustomerClipCostRow } from "./CustomerClipCostRow";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

describe("CustomerClipCostRow", () => {
  let container: HTMLDivElement;
  let root: Root | null;

  beforeEach(() => {
    costSummary.mockReset();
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

  async function renderRow(enabled: boolean) {
    await act(async () => {
      root?.render(
        <NextIntlClientProvider locale="en" messages={{ admin }} timeZone="UTC">
          <CustomerClipCostRow enabled={enabled} />
        </NextIntlClientProvider>,
      );
      await Promise.resolve();
    });
  }

  it("renders nothing when customer clips are disabled", async () => {
    await renderRow(false);
    expect(container.textContent).toBe("");
  });

  it("shows spend vs cap when the API responds", async () => {
    costSummary.mockResolvedValueOnce({
      month_key: "2026-12",
      spend_usd_micros: 500_000,
      cap_usd_micros: 3_000_000,
      headroom_usd_micros: 2_500_000,
      uploads_paused: false,
    });
    await renderRow(true);
    await vi.waitFor(() =>
      expect(container.querySelector('[data-testid="customer-clip-cost-spend"]')).not.toBeNull(),
    );
    expect(container.textContent).toMatch(/\$0\.50 of \$3\.00/);
  });

  it("shows an error when the cost endpoint fails", async () => {
    costSummary.mockRejectedValueOnce(new Error("404"));
    await renderRow(true);
    await vi.waitFor(() =>
      expect(container.querySelector('[data-testid="customer-clip-cost-error"]')).not.toBeNull(),
    );
  });
});
