// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DisputeReviewDetail } from "./DisputeReviewDetail";

import type { DisputeDetail } from "./api";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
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
  disputesApi: { request: (...args: unknown[]) => request(...args) },
}));
vi.mock("./DecisionPanel", () => ({
  DecisionPanel: () => <div data-testid="decision-panel" />,
}));
vi.mock("./ContextPanel", () => ({ ContextPanel: () => null }));
vi.mock("./EvidenceViewer", () => ({ EvidenceViewer: () => null }));
vi.mock("./DisputeSlaBadge", () => ({ DisputeSlaBadge: () => null }));

const detailFixture: DisputeDetail = {
  id: "dsp-1",
  order_id: "ord-1",
  status: "open",
  opener_user_id: "u1",
  vendor_response: null,
  admin_decision: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  sla_badge: "on_track",
  age_hours: 2,
  evidence: [],
  evidence_available: true,
  decidable: true,
  order: {
    id: "ord-1",
    status: "paid",
    fulfilment: "delivery",
    delivery_fee_ngwee: 0,
    order_total_ngwee: 50000,
    vendor_display_name: "Shop",
    vendor_slug: "shop",
    customer_phone: "+260971234567",
    customer_display_name: "Buyer",
    items: [],
    payments: [],
    ledger: [],
  },
};

let root: Root | undefined;
let container: HTMLDivElement | undefined;

async function mount() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<DisputeReviewDetail locale="en" disputeId="dsp-1" />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  request.mockReset();
  request.mockResolvedValue(detailFixture);
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  document.body.innerHTML = "";
});

describe("DisputeReviewDetail", () => {
  it("shows skeleton loading while the dispute fetch is pending", async () => {
    request.mockImplementation(() => new Promise(() => {}));
    await mount();
    expect(document.body.querySelector("[data-testid='admin-loading']")).toBeTruthy();
  });

  it("renders the review shell when data loads", async () => {
    await mount();
    await act(async () => {
      await Promise.resolve();
    });
    expect(document.body.querySelector("[data-testid='dispute-review-detail']")).toBeTruthy();
    expect(document.body.textContent).toContain("title");
    const back = document.body.querySelector(`a[href="/en/disputes"]`) as HTMLAnchorElement;
    expect(back?.className).toContain("min-h-11");
  });

  it("shows what the buyer wrote, or says that nothing was written", async () => {
    request.mockResolvedValue({ ...detailFixture, customer_statement: "The box was empty" });
    await mount();
    const section = () =>
      document.body.querySelector("[data-testid='dispute-customer-statement']")?.textContent;
    expect(section()).toContain("The box was empty");
    await act(async () => root?.unmount());
    container?.remove();
    request.mockResolvedValue(detailFixture);
    await mount();
    expect(section()).toContain("customerStatementEmpty");
  });

  it("renders retry on load failure", async () => {
    request.mockRejectedValue(new Error("network"));
    await mount();
    await act(async () => {
      await Promise.resolve();
    });
    expect(document.body.querySelector("[data-testid='admin-load-error']")).toBeTruthy();
  });
});
