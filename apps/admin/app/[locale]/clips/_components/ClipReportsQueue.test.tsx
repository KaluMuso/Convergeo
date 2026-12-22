// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ClipReportsQueue } from "./ClipReportsQueue";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const reports = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("./api", () => ({
  adminClipsApi: {
    reports: () => reports(),
    dismissReport: vi.fn(),
    upholdReport: vi.fn(),
  },
}));

let root: Root | undefined;

async function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(<ClipReportsQueue />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  reports.mockReset();
});

afterEach(async () => {
  await act(async () => root?.unmount());
  document.body.innerHTML = "";
});

describe("ClipReportsQueue", () => {
  it("renders the empty state when there are no reports", async () => {
    reports.mockResolvedValue({ items: [] });
    await mount();
    expect(document.body.querySelector("[data-testid='admin-reports-empty']")).not.toBeNull();
  });

  it("exposes dismiss and uphold actions for a queued report", async () => {
    reports.mockResolvedValue({
      items: [
        {
          report_id: "r-1",
          clip_id: "c-1",
          clip_status: "published",
          reason: "Misleading price",
          created_at: null,
          age_hours: 5,
          sla_breached: false,
        },
      ],
    });
    await mount();
    expect(document.body.querySelector("[data-testid='admin-report-dismiss']")).not.toBeNull();
    expect(document.body.querySelector("[data-testid='admin-report-uphold']")?.className).toContain(
      "min-h-11",
    );
  });
});
