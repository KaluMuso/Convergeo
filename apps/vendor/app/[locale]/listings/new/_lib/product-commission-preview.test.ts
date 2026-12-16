import { describe, expect, it } from "vitest";

import { resolveProductCommissionPreview } from "./product-commission-preview";

const category = {
  category_key: "electronics",
  rate_bps: 500,
  rate_percent: 5,
};

describe("resolveProductCommissionPreview", () => {
  it("uses the category rate when there is no active override", () => {
    const result = resolveProductCommissionPreview(category, null);
    expect(result.commission.rate_percent).toBe(5);
    expect(result.foundingLine).toBeNull();
  });

  it("uses the active override rate and exposes founding line metadata", () => {
    const result = resolveProductCommissionPreview(category, {
      override_id: "ovr-1",
      rate_bps: 0,
      rate_percent: 0,
      ends_at: "2026-03-01T12:00:00+00:00",
    });
    expect(result.commission.rate_percent).toBe(0);
    expect(result.foundingLine).toEqual({
      ratePercent: 0,
      endsAtIso: "2026-03-01T12:00:00+00:00",
    });
  });

  it("treats an expired override as none when the caller passes null", () => {
    const result = resolveProductCommissionPreview(category, null);
    expect(result.commission.rate_bps).toBe(500);
    expect(result.foundingLine).toBeNull();
  });
});
