// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { OrderDetailView } from "./OrderDetailView";

import type { OrderDetail } from "./api";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();

vi.mock("next-intl", () => {
  const detail = (key: string, values?: Record<string, unknown>) =>
    values ? `admin.orders.detail.${key}:${JSON.stringify(values)}` : `admin.orders.detail.${key}`;
  const funding = (key: string) => `services.funding.${key}`;
  return {
    useLocale: () => "en",
    useFormatter: () => ({ dateTime: (value: Date) => value.toISOString() }),
    useTranslations: (ns?: string) => {
      if (ns === "services.funding") return funding;
      return detail;
    },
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
vi.mock("../../../../lib/payout-posture", () => ({
  payoutsEnabled: () => false,
}));
vi.mock("../../../../lib/roles-api", () => ({
  useAdminPermissions: () => ({ unrestricted: false, permissions: ["logistics.manage"] }),
}));
vi.mock("./api", () => ({
  ordersApi: { request: (...args: unknown[]) => request(...args) },
}));
vi.mock("./DeliveryCard", () => ({
  DeliveryCard: () => null,
  pickDispatch: (_order: unknown, board: { dispatches?: unknown[] } | null) =>
    board?.dispatches?.[0] ?? null,
}));
vi.mock("./DispatchPanel", () => ({
  DispatchPanel: ({ events }: { events: string[] }) => (
    <div data-testid="manual-events">{events.join(",")}</div>
  ),
}));
vi.mock("./EscrowPanel", () => ({ EscrowPanel: () => null }));
vi.mock("./InterventionPanel", () => ({ InterventionPanel: () => null }));
vi.mock("./OrderStatusStepper", () => ({ OrderStatusStepper: () => null }));
vi.mock("./OrderTimeline", () => ({ OrderTimeline: () => null }));
vi.mock("../../_components/CopyButton", () => ({ CopyButton: () => null }));

const order: OrderDetail = {
  id: "ord-abc",
  status: "paid",
  fulfilment: "delivery",
  cod: false,
  cod_phone_confirmed_at: null,
  cod_phone_confirmed_by: null,
  delivery_fee_ngwee: 1500,
  checkout_group_id: "cg-1",
  vendor_id: "v1",
  vendor_display_name: "Shop",
  vendor_slug: "shop",
  customer_id: "c1",
  customer_phone: "+260971234567",
  customer_display_name: "Buyer",
  created_at: "2026-01-01T00:00:00Z",
  items: [
    {
      id: "li-1",
      item_kind: "product",
      qty: 1,
      unit_price_ngwee: 10000,
      title_snapshot: "Case",
    },
  ],
  payments: [],
  ledger: [],
  timeline: [],
};

let root: Root | undefined;
let container: HTMLDivElement | undefined;

async function mount() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<OrderDetailView locale="en" orderId="ord-abc" />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (path: string) => {
    if (path.includes("dispatch")) throw new Error("no board");
    return order;
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  document.body.innerHTML = "";
});

describe("OrderDetailView", () => {
  it("renders order header with a back link after load", async () => {
    await mount();
    await act(async () => {
      await Promise.resolve();
    });
    expect(document.body.querySelector("[data-testid='order-detail-view']")).toBeTruthy();
    const back = document.body.querySelector('a[href="/en/orders"]') as HTMLAnchorElement;
    expect(back?.className).toContain("min-h-11");
    expect(document.body.textContent).toContain("ord-abc");
  });

  it("surfaces load failure with retry", async () => {
    request.mockImplementation(async () => {
      throw new Error("fail");
    });
    await mount();
    await act(async () => {
      await Promise.resolve();
    });
    expect(document.body.querySelector("[data-testid='admin-load-error']")).toBeTruthy();
  });

  it("sends a ready delivery order to the dispatch board for the courier steps", async () => {
    request.mockImplementation(async (path: string) => {
      if (path.includes("dispatch")) throw new Error("no board");
      return { ...order, status: "ready" };
    });
    await mount();
    await act(async () => {
      await Promise.resolve();
    });
    const link = document.body.querySelector("[data-testid='courier-steps'] a");
    expect(link?.getAttribute("href")).toBe("/en/orders/dispatch");
  });

  it.each([
    ["the board cannot be loaded", null, null],
    ["a courier request is open", { dispatches: [{ status: "requested" }] }, null],
    ["no courier request is open", { dispatches: [] }, "ship"],
  ])("on a ready delivery order, when %s", async (_case, board, offered) => {
    request.mockImplementation(async (path: string) => {
      if (path.includes("dispatch")) {
        if (!board) throw new Error("no board");
        return board;
      }
      return { ...order, status: "ready", cod: true };
    });
    await mount();
    await act(async () => {
      await Promise.resolve();
    });
    const events = document.body.querySelector("[data-testid='manual-events']");
    expect(events?.textContent ?? null).toBe(offered);
  });
});
