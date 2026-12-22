// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ClipAnalyticsPanel } from "./ClipAnalyticsPanel";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const analytics = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("./api", () => ({
  adminClipsApi: {
    analytics: () => analytics(),
    resetKillSwitch: vi.fn(),
  },
}));

let root: Root | undefined;

async function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(<ClipAnalyticsPanel />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  analytics.mockReset();
  analytics.mockResolvedValue({
    cost: {
      month_key: "2026-11",
      spend_usd_micros: 1_000_000,
      cap_usd_micros: 10_000_000,
      headroom_usd_micros: 9_000_000,
      uploads_paused: false,
    },
    funnel: {
      published_clips: 3,
      pending_review: 1,
      rejected: 0,
      taken_down: 0,
      views: 40,
      likes: 5,
      add_to_carts: 2,
      attributed_orders: 1,
    },
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  document.body.innerHTML = "";
});

describe("ClipAnalyticsPanel", () => {
  it("shows spend metrics with labelled sections at narrow widths", async () => {
    await mount();
    expect(document.body.querySelector("#clip-analytics-cost-title")).not.toBeNull();
    expect(
      document.body.querySelector("[data-testid='clip-analytics-spend']")?.textContent,
    ).toBeTruthy();
    expect(document.body.querySelector("[data-testid='clip-analytics']")?.className).toContain(
      "min-w-0",
    );
  });
});
