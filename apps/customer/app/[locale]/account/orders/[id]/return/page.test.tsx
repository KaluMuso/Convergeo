import { describe, expect, it, vi } from "vitest";

import orders from "../../../../../../../../packages/i18n/messages/en/orders.json";

const getOrder = vi.fn().mockResolvedValue({
  id: "ord-1",
  items: [{ id: "item-1", title: "Lamp" }],
});

vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number) {
      super("api");
      this.status = status;
    }
  },
  apiErrorMessages: () => ({}),
}));

vi.mock("../../_components/orders-api", () => ({
  createOrdersApiClient: () => ({ getOrder }),
}));

vi.mock("../../../_components/account-server", () => ({
  getAccountAccessToken: vi.fn().mockResolvedValue("token"),
}));

vi.mock("./_components/return-form", () => ({
  ReturnForm: ({ labels }: { labels: { title: string } }) => labels.title,
}));

vi.mock("next/dynamic", () => ({
  default: (loader: () => Promise<{ ReturnForm: unknown }>) => {
    void loader;
    return ({ labels }: { labels: { title: string } }) => labels.title;
  },
}));

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({ common: {} }),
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

import OrderReturnPage from "./page";

describe("order return page", () => {
  it("loads the order and passes return labels to the form", async () => {
    const tree = await OrderReturnPage({
      params: Promise.resolve({ locale: "en", id: "ord-1" }),
      searchParams: Promise.resolve({}),
    });
    expect(getOrder).toHaveBeenCalledWith("ord-1");
    expect(JSON.stringify(tree)).toContain(orders.return.title);
  });

  it("asks which item when the order has several and none is chosen", async () => {
    getOrder.mockResolvedValueOnce({
      id: "ord-2",
      items: [
        { id: "item-1", title: "Lamp" },
        { id: "item-2", title: "Kettle" },
      ],
    });
    const tree = JSON.stringify(
      await OrderReturnPage({
        params: Promise.resolve({ locale: "en", id: "ord-2" }),
        searchParams: Promise.resolve({}),
      }),
    );
    expect(tree).toContain(orders.return.chooseItem);
    expect(tree).toContain("Kettle");
    expect(tree).toContain("return?item=item-2");
    expect(tree).not.toContain(orders.return.title);
  });

  it("goes straight to the form when an item is chosen", async () => {
    getOrder.mockResolvedValueOnce({
      id: "ord-2",
      items: [
        { id: "item-1", title: "Lamp" },
        { id: "item-2", title: "Kettle" },
      ],
    });
    const tree = await OrderReturnPage({
      params: Promise.resolve({ locale: "en", id: "ord-2" }),
      searchParams: Promise.resolve({ item: "item-2" }),
    });
    expect(JSON.stringify(tree)).toContain(orders.return.title);
    expect(JSON.stringify(tree)).toContain("item-2");
    expect(JSON.stringify(tree)).not.toContain("item-1");
  });

  it("shows not found for an item that is not on the order", async () => {
    await expect(
      OrderReturnPage({
        params: Promise.resolve({ locale: "en", id: "ord-1" }),
        searchParams: Promise.resolve({ item: "other" }),
      }),
    ).rejects.toThrow();
  });
});
