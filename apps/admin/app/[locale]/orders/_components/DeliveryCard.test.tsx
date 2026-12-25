// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DeliveryCard } from "./DeliveryCard";

import type { OrderDetail } from "./api";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => `delivery.${key}`,
}));
vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));
vi.mock("./api", () => ({
  ordersApi: { request: async () => ({ text: "" }) },
}));
vi.mock("../../_components/CopyButton", () => ({
  CopyButton: () => <button type="button">copy</button>,
}));

function orderWith(phone: string | null): OrderDetail {
  return {
    id: "ord-abc",
    status: "paid",
    fulfilment: "pickup",
    cod: false,
    cod_phone_confirmed_at: null,
    cod_phone_confirmed_by: null,
    delivery_fee_ngwee: 0,
    checkout_group_id: "cg-1",
    vendor_id: "v1",
    vendor_display_name: "Shop",
    vendor_slug: "shop",
    customer_id: "c1",
    customer_phone: phone,
    customer_display_name: "Buyer",
    created_at: "2026-01-01T00:00:00Z",
    items: [],
    payments: [],
    ledger: [],
    timeline: [],
  };
}

let root: Root | undefined;
let container: HTMLDivElement | undefined;

async function mount(phone: string | null, extra: Partial<OrderDetail> = {}) {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(
      <DeliveryCard locale="en" order={{ ...orderWith(phone), ...extra }} board={null} />,
    );
    await Promise.resolve();
  });
}

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  document.body.innerHTML = "";
});

describe("DeliveryCard customer phone", () => {
  it("offers call, copy and WhatsApp for a full number", async () => {
    await mount("+260971234567");
    expect(document.querySelector('a[href="tel:+260971234567"]')).toBeTruthy();
    expect(document.querySelector('a[href^="https://wa.me/"]')).toBeTruthy();
    expect(document.querySelector("[data-testid='phone-masked']")).toBeNull();
  });

  it("shows a masked number as plain text with no call or WhatsApp link", async () => {
    await mount("••••4567");
    const masked = document.querySelector("[data-testid='phone-masked']");
    expect(masked?.textContent).toBe("••••4567");
    expect(document.querySelector('a[href^="tel:"]')).toBeNull();
    expect(document.querySelector('a[href^="https://wa.me/"]')).toBeNull();
    expect(document.body.textContent).not.toContain("copy");
  });

  it("says when the number is the one typed at checkout", async () => {
    await mount("+260971234567", { customer_phone_unverified: true });
    expect(document.querySelector("[data-testid='phone-unverified']")).toBeTruthy();
  });

  it("adds no note to a profile number", async () => {
    await mount("+260971234567");
    expect(document.querySelector("[data-testid='phone-unverified']")).toBeNull();
  });
});
