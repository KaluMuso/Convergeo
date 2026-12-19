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
  loadNamespace: async () => ({
    sticker: { meta: { title: "Shop sticker", description: "Print your QR" } },
  }),
  LOCALES: ["en"],
}));
vi.mock("../../../lib/route-capabilities", () => ({
  isShopStickerRouteAccessible: async () => mocks.flagOn,
}));
vi.mock("../_components/vendor-page", () => ({ VendorPage: () => null }));
vi.mock("./_components/sticker-view", () => ({ StickerView: () => null }));

import StickerPage, { generateMetadata } from "./page";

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

  it("exposes sticker metadata when the flag is on", async () => {
    mocks.flagOn = true;
    const meta = await generateMetadata({ params: Promise.resolve({ locale: "en" }) });
    expect(meta.title).toBe("Shop sticker");
    expect(meta.robots).toEqual({ index: false, follow: false });
  });
});
