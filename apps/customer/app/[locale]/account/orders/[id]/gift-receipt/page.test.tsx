import React from "react";
import { describe, expect, it, vi } from "vitest";

import orders from "../../../../../../../../packages/i18n/messages/en/orders.json";

const getGiftReceipt = vi.fn().mockResolvedValue({
  recipient_name: "Mwila",
  vendor_name: "Kantu Crafts",
  message: "Happy birthday!",
  items: [{ title: "Basket", variant_options: [], qty: 1 }],
});

vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number) {
      super("api");
      this.status = status;
    }
  },
}));

vi.mock("../../_components/orders-api", () => ({
  createOrdersApiClient: () => ({ getGiftReceipt }),
}));

vi.mock("../../../_components/account-list-server", () => ({
  getAccountListSession: vi.fn().mockResolvedValue({
    accountId: "acct-1",
    accessToken: "token",
  }),
}));

vi.mock("../../../_components/account-list-boundary", () => ({
  AccountListBoundary: ({ children }: { children: React.ReactNode }) => children,
}));

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({}),
  setRequestLocale: vi.fn(),
  getRequestConfig: (config: unknown) => config,
}));

vi.mock("@vergeo/i18n", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/i18n")>();
  return {
    ...actual,
    loadNamespace: vi.fn().mockResolvedValue(orders),
  };
});

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

import GiftReceiptPage from "./page";

function textOf(node: unknown): string {
  if (typeof node === "string") return node;
  if (Array.isArray(node)) return node.map(textOf).join("");
  if (node && typeof node === "object" && "props" in node) {
    return textOf((node as { props: { children?: unknown } }).props.children);
  }
  return "";
}

describe("gift receipt page", () => {
  it("renders items without prices for sharing", async () => {
    const tree = await GiftReceiptPage({
      params: Promise.resolve({ locale: "en", id: "ord-1" }),
    });
    const text = textOf(tree);
    expect(text).toContain(orders.gift.receiptTitle);
    expect(text).toContain("Basket");
    expect(text).toContain(orders.gift.noPrices);
    expect(getGiftReceipt).toHaveBeenCalledWith("ord-1");
  });
});
