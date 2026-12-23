import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ flagOn: false }));

class NotFoundError extends Error {}

vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new NotFoundError("NEXT_NOT_FOUND");
  },
}));
vi.mock("next-intl/server", () => ({ setRequestLocale: () => undefined }));
vi.mock("@vergeo/i18n", () => ({
  loadNamespace: async () => ({}),
  LOCALES: ["en"],
}));
vi.mock("../../../lib/route-capabilities", () => ({
  isShopStickerRouteAccessible: async () => mocks.flagOn,
}));
vi.mock("../_components/vendor-page", () => ({ VendorPage: () => null }));
vi.mock("./_components/sticker-view", () => ({ StickerView: () => null }));

import StickerPage from "./page";

beforeEach(() => {
  mocks.flagOn = false;
});

describe("sticker page", () => {
  it("404s while the shop_sticker_qr flag is off", async () => {
    await expect(StickerPage({ params: Promise.resolve({ locale: "en" }) })).rejects.toBeInstanceOf(
      NotFoundError,
    );
  });

  it("renders when the flag is on", async () => {
    mocks.flagOn = true;
    const element = await StickerPage({
      params: Promise.resolve({ locale: "en" }),
    });
    expect(element).toBeTruthy();
  });
});
