// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ReturnsBoard } from "./ReturnsBoard";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.hoisted(() => vi.fn());
vi.mock("next-intl", () => {
  const t = (key: string, values?: Record<string, string>) =>
    values ? `${key}(${Object.values(values).join(" · ")})` : key;
  return { useTranslations: () => t };
});
vi.mock("../../_components/api", () => ({ ordersApi: { request } }));
vi.mock("../../../../../lib/roles-api", () => ({
  useAdminPermissions: () => ({ unrestricted: false, permissions: ["support.manage"] }),
}));

const ROW = {
  id: "a0000000-0000-4000-8000-000000000001",
  status: "requested",
  lane: 1,
  order_id: "b0000000-0000-4000-8000-000000000001",
  item_title: "Kettle",
  item_total_ngwee: 30_000,
  photo_count: 0,
  customer_display_name: "Mwila",
  customer_phone: "hidden 567",
  vendor_display_name: "Chitenge House",
  sla_badge: "overdue",
  created_at: "2026-12-20T10:00:00+00:00",
};

let root: Root;
let container: HTMLDivElement;

beforeEach(() => {
  request.mockReset();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
});

describe("ReturnsBoard", () => {
  it("shows who, what and the clock, and has no clock when nobody waits for the shop", async () => {
    request.mockResolvedValue({
      items: [
        ROW,
        { ...ROW, id: "c0000000-0000-4000-8000-000000000001", status: "approved", sla_badge: null },
      ],
    });
    await act(async () => root.render(<ReturnsBoard locale="en" />));
    const [waiting, approved] = [...container.querySelectorAll("li")].map((li) => li.textContent);
    expect(waiting).toContain("Kettle · itemTotal(K300.00)");
    expect(waiting).toContain("buyer(Mwila · hidden 567)");
    expect(waiting).toContain("shop(Chitenge House)");
    expect(waiting).toContain("statusRequested");
    expect(waiting).not.toContain("requested");
    expect(waiting).toContain("overdue");
    expect(approved).toContain("statusApproved");
    expect(approved).not.toContain("overdue");
    // Support staff can't open order details, so there is no link to them.
    expect(container.querySelector("a")).toBeNull();
  });
});
