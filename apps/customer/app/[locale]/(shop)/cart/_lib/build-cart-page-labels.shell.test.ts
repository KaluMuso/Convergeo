import { describe, expect, it } from "vitest";

import { resolveCartShellCopy } from "./build-cart-page-labels";

describe("resolveCartShellCopy", () => {
  it.each(["en", "bem", "nya", "fr"])("resolves the escrow trust line in %s", async (locale) => {
    const copy = await resolveCartShellCopy(locale);
    expect(copy.trust.trim().length).toBeGreaterThan(0);
    expect(copy.trust).not.toContain("escrowExplainer");
  });
});
