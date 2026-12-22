// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ClipDecisionPanel } from "./ClipDecisionPanel";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const detail = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("next/link", () => ({
  default: ({ children }: { children: React.ReactNode }) => <a href="/clips">{children}</a>,
}));
vi.mock("./api", () => ({
  adminClipsApi: {
    detail: (...args: unknown[]) => detail(...args),
    approve: vi.fn(),
    reject: vi.fn(),
    takedown: vi.fn(),
  },
}));

const CLIP_DETAIL = {
  clip_id: "clip-1",
  vendor_id: "v-1",
  vendor_name: "Pilot Shop",
  vendor_status: "active",
  vendor_kyc_tier: 2,
  status: "pending_review",
  caption: "New stock",
  category_id: null,
  duration_s: 12,
  poster_url: null,
  preview_urls: { "720p": "https://example.invalid/preview.mp4" },
  preview_expires_in_s: 900,
  media_ready: true,
  media_problems: [],
  screen_verdict: "passed",
  linked_listings: [],
  report_count: 0,
  repeat_offender_count: 0,
};

let root: Root | undefined;

async function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(<ClipDecisionPanel clipId="clip-1" locale="en" />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  detail.mockReset();
  detail.mockResolvedValue(CLIP_DETAIL);
});

afterEach(async () => {
  await act(async () => root?.unmount());
  document.body.innerHTML = "";
});

describe("ClipDecisionPanel", () => {
  it("renders the review surface with titled landmark and tap targets", async () => {
    await mount();
    expect(document.body.querySelector("[data-testid='admin-clip-detail']")).not.toBeNull();
    expect(document.body.querySelector("#admin-clip-detail-title")).not.toBeNull();
    const approve = document.body.querySelector(
      "[data-testid='admin-clip-approve']",
    ) as HTMLButtonElement;
    expect(approve.className).toContain("min-h-11");
    expect(document.body.querySelector("[data-testid='admin-clip-detail']")?.className).toContain(
      "min-w-0",
    );
  });
});
