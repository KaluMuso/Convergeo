import { describe, expect, it } from "vitest";

import { SHOPS_PILOT_DISPLAY_DEFAULTS } from "./shops-pilot-display";

describe("shops pilot display defaults", () => {
  it("mirrors platform_config cod cap and payout threshold seeds", () => {
    expect(SHOPS_PILOT_DISPLAY_DEFAULTS.codCapNgwee).toBe(50_000);
    expect(SHOPS_PILOT_DISPLAY_DEFAULTS.payoutThresholdNgwee).toBe(30_000);
  });
});
