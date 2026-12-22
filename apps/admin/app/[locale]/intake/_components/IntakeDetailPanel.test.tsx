// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { IntakeDetailPanel } from "./IntakeDetailPanel";

import type { IntakeDetail } from "./api";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  const tQueue = (key: string) => `queue.${key}`;
  return {
    useTranslations: (ns?: string) => (ns === "admin.intake.queue" ? tQueue : t),
  };
});
vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    className,
  }: {
    href: string;
    children: React.ReactNode;
    className?: string;
  }) => (
    <a href={href} className={className}>
      {children}
    </a>
  ),
}));
vi.mock("./api", () => ({
  intakeApi: { request: (...args: unknown[]) => request(...args) },
  intakeActionPath: (id: string, action: string) => `/admin/intake/${id}/${action}`,
}));

const detail: IntakeDetail = {
  session_id: "s1",
  status: "pending_admin_review",
  vendor_id: "v1",
  vendor_display_name: "Vendor",
  vendor_status: "active",
  vendor_kyc_tier: 1,
  listing_id: null,
  listing_status: null,
  draft: { title: "Phone", price_ngwee: 100000 },
  provenance: [],
  media: [],
  warnings: [],
  canonical_candidates: [],
  listing_diff: [],
  admin_notes: null,
};

let root: Root | undefined;
let container: HTMLDivElement | undefined;

async function mount() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<IntakeDetailPanel locale="en" sessionId="s1" />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  request.mockReset();
  request.mockResolvedValue(detail);
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  document.body.innerHTML = "";
});

describe("IntakeDetailPanel", () => {
  it("loads draft review actions with tap-sized controls", async () => {
    await mount();
    await act(async () => {
      await Promise.resolve();
    });
    expect(document.body.querySelector("[data-testid='intake-detail']")).toBeTruthy();
    const approve = document.body.querySelector(
      "[data-testid='intake-approve']",
    ) as HTMLButtonElement;
    expect(approve?.className).toContain("min-h-11");
    expect(document.body.querySelector(".overflow-x-auto")).toBeTruthy();
  });

  it("requires a reason before reject", async () => {
    await mount();
    await act(async () => {
      await Promise.resolve();
    });
    const reject = document.body.querySelector(
      "[data-testid='intake-reject']",
    ) as HTMLButtonElement;
    await act(async () => {
      reject.click();
    });
    expect(document.body.querySelector('[role="alert"]')?.textContent).toContain(
      "errors.reasonRequired",
    );
    expect(request).toHaveBeenCalledTimes(1);
  });
});
