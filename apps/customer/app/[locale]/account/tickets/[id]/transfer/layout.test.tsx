import { beforeEach, describe, expect, it, vi } from "vitest";

const fetchStorefrontConfig = vi.hoisted(() => vi.fn());
vi.mock("../../../../../../lib/storefront-config", () => ({ fetchStorefrontConfig }));
vi.mock("../../../../../../lib/page-title", () => ({ buildPageMetadata: vi.fn() }));
vi.mock("next-intl/server", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next-intl/server")>()),
  setRequestLocale: vi.fn(),
}));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NOT_FOUND");
  },
}));

import TicketTransferLayout from "./layout";

const open = () =>
  TicketTransferLayout({ children: "form", params: Promise.resolve({ locale: "en" }) });

describe("ticket sending page", () => {
  beforeEach(() => fetchStorefrontConfig.mockReset());

  it("does not exist while sending is off", async () => {
    fetchStorefrontConfig.mockResolvedValue({ ticketSendingLive: false });
    await expect(open()).rejects.toThrow("NOT_FOUND");
  });

  it("opens once sending is on", async () => {
    fetchStorefrontConfig.mockResolvedValue({ ticketSendingLive: true });
    await expect(open()).resolves.toBeTruthy();
  });
});
