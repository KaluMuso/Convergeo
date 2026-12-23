import { describe, expect, it, vi } from "vitest";

import orders from "../../../../../../../../packages/i18n/messages/en/orders.json";

const getOrder = vi.fn().mockResolvedValue({ id: "ord-1" });
vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  const request = vi
    .fn()
    .mockRejectedValue(new actual.ApiError("not_found", "missing", { status: 404 }));
  return {
    ...actual,
    createApiClient: () => ({ request }),
  };
});

vi.mock("../../_components/orders-api", () => ({
  createOrdersApiClient: () => ({ getOrder }),
}));

vi.mock("../../../_components/account-server", () => ({
  getAccountAccessToken: vi.fn().mockResolvedValue("token"),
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

vi.mock("../../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
}));

import AccountOrderDisputePage from "./page";

describe("order dispute page", () => {
  it("loads the order and passes translated labels to the client view", async () => {
    const result = await AccountOrderDisputePage({
      params: Promise.resolve({ locale: "en", id: "ord-1" }),
    });
    expect(getOrder).toHaveBeenCalledWith("ord-1");
    expect(result).toMatchObject({
      props: {
        orderId: "ord-1",
        labels: expect.objectContaining({ title: orders.dispute.title }),
      },
    });
  });
});
