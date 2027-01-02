import { describe, expect, it, vi } from "vitest";

import { expiringLicences, listingWork, loadHomeWork } from "./home-work";

const request = vi.hoisted(() => vi.fn());
vi.mock("@vergeo/config", () => ({ createApiClient: () => ({ request }) }));

describe("Today sources", () => {
  it("checks only known photos and tracked stock on live products", () => {
    const row = { status: "active", stock_mode: "tracked" as const, stock_qty: 3, images: [] };
    expect(
      listingWork([
        row,
        { ...row, status: "draft" },
        { ...row, status: "removed" },
        { ...row, stock_qty: 4, images: undefined },
        { ...row, stock_mode: "always_available", images: undefined },
        { ...row, stock_qty: null, images: undefined },
      ]),
    ).toEqual({ photos: 1, lowStock: 1, drafts: 1 });
  });
  it("includes today through day 30 in Lusaka for verified licences only", () => {
    const row = { id: "a", regulator: "R", status: "verified", expires_on: "2027-01-01" };
    const last = { ...row, expires_on: "2027-01-31" };
    expect(
      expiringLicences(
        [
          row,
          last,
          { ...row, status: "pending" },
          { ...row, expires_on: "2026-12-31" },
          { ...row, expires_on: "2027-02-01" },
        ],
        Date.parse("2026-12-31T22:01:00Z"),
      ),
    ).toEqual([row, last]);
  });
  it("keeps returns and profile when licences fail and skips disabled questions", async () => {
    request.mockImplementation(async (path: string) => {
      if (path === "/returns/vendor") return [{}];
      if (path === "/vendor/profile") return { completeness: { hours: true }, landmark: "  " };
      throw new Error("offline");
    });
    expect(
      await loadHomeWork(() => "token", { questions: false, returns: true, profile: true }),
    ).toMatchObject({ returns: 1, profile: true, licences: 0, incomplete: true });
    expect(request).not.toHaveBeenCalledWith("/vendor/product-questions");
  });

  it.each([80, 100])(
    "uses the profile score even when hours and landmark are set (%i)",
    async (score) => {
      request.mockImplementation(async (path: string) =>
        path === "/vendor/profile"
          ? { completeness_score: score, completeness: { hours: true }, landmark: "Market" }
          : { items: [] },
      );
      expect(
        await loadHomeWork(() => "token", { questions: false, returns: false, profile: true }),
      ).toMatchObject({ profile: false, profileComplete: score === 100 });
    },
  );
});
