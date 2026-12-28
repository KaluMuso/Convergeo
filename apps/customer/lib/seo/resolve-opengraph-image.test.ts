import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ParsedOgImageQuery } from "./opengraph-image-query";
import { resolveOpenGraphImageFields } from "./resolve-opengraph-image";

vi.mock("../../app/[locale]/(shop)/_components/pdp/fetch-product", () => ({
  fetchProduct: vi.fn(),
}));

vi.mock("../../app/[locale]/(shop)/_components/detail-fetch/fetch-vendor", () => ({
  fetchVendorProfile: vi.fn(),
  VendorRateLimitedError: class VendorRateLimitedError extends Error {
    name = "VendorRateLimitedError";
  },
}));

vi.mock("../../app/[locale]/(shop)/_components/detail-fetch/fetch-service", () => ({
  fetchServiceDetail: vi.fn(),
}));

vi.mock("../../app/[locale]/(shop)/_components/detail-fetch/fetch-event", () => ({
  fetchEventDetail: vi.fn(),
}));

import { fetchEventDetail } from "../../app/[locale]/(shop)/_components/detail-fetch/fetch-event";
import { fetchServiceDetail } from "../../app/[locale]/(shop)/_components/detail-fetch/fetch-service";
import { fetchVendorProfile } from "../../app/[locale]/(shop)/_components/detail-fetch/fetch-vendor";
import { fetchProduct } from "../../app/[locale]/(shop)/_components/pdp/fetch-product";

describe("resolveOpenGraphImageFields", () => {
  beforeEach(() => {
    vi.mocked(fetchProduct).mockReset();
    vi.mocked(fetchVendorProfile).mockReset();
    vi.mocked(fetchServiceDetail).mockReset();
    vi.mocked(fetchEventDetail).mockReset();
  });

  it("returns null for home and invalid queries", async () => {
    await expect(resolveOpenGraphImageFields({ kind: "home" })).resolves.toBeNull();
    await expect(resolveOpenGraphImageFields({ kind: "invalid" })).resolves.toBeNull();
  });

  it("maps product reads to name and price", async () => {
    vi.mocked(fetchProduct).mockResolvedValue({
      kind: "product",
      data: {
        name: "Itel A70",
        slug: "itel-a70",
        listings: [{ price_ngwee: 50000 }],
      },
    } as never);

    const query: ParsedOgImageQuery = { kind: "entity", type: "product", slug: "itel-a70" };
    await expect(resolveOpenGraphImageFields(query)).resolves.toEqual({
      name: "Itel A70",
      price: "K500.00",
    });
  });

  it("returns null when the public read misses", async () => {
    vi.mocked(fetchProduct).mockResolvedValue({ kind: "not_found" });
    const query: ParsedOgImageQuery = { kind: "entity", type: "product", slug: "missing" };
    await expect(resolveOpenGraphImageFields(query)).resolves.toBeNull();
  });
});
