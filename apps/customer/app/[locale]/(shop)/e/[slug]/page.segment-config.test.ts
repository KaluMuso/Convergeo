import { describe, expect, it } from "vitest";

import { dynamic } from "./page";

/**
 * Regression for #1358: production 500 when this segment exported both
 * `revalidate` and used `cookies()` for private-event access.
 */
describe("EventDetailPage segment config", () => {
  it("is force-dynamic so cookies() does not conflict with ISR segment config", () => {
    expect(dynamic).toBe("force-dynamic");
  });
});
