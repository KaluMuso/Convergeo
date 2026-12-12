import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

describe("EventStickyCta chrome", () => {
  it("is a solid chrome bottom bar, not a translucent surface", () => {
    const src = readFileSync(join(__dirname, "event-sticky-cta.tsx"), "utf8");
    expect(src).toContain('chromeClass("bottom")');
    expect(src).not.toMatch(/bg-surface\/95|backdrop-blur|glassClass/);
  });
});
