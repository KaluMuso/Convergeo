import { describe, expect, it } from "vitest";

import {
  assertSegmentAllowsRequestCookies,
  DYNAMIC_SERVER_USAGE,
  DynamicServerUsageError,
  segmentUsesStaticIsrShell,
} from "./static-segment-cookie-conflict";

describe("static-segment-cookie-conflict", () => {
  it("treats pre-fix ISR exports as a static shell", () => {
    expect(segmentUsesStaticIsrShell({ revalidate: 300 })).toBe(true);
    expect(segmentUsesStaticIsrShell({ dynamic: "force-dynamic" })).toBe(false);
  });

  it("throws DYNAMIC_SERVER_USAGE when cookies run inside the static shell", async () => {
    await expect(
      assertSegmentAllowsRequestCookies({ revalidate: 300 }, async () => "cookies read"),
    ).rejects.toBeInstanceOf(DynamicServerUsageError);

    await expect(
      assertSegmentAllowsRequestCookies({ revalidate: 300 }, async () => "cookies read"),
    ).rejects.toMatchObject({ digest: DYNAMIC_SERVER_USAGE });
  });
});
