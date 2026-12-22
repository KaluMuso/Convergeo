import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const globalsCss = readFileSync(resolve(import.meta.dirname, "globals.css"), "utf8");

describe("on-screen keyboard (phones)", () => {
  it("parks the bottom bar, round buttons and install prompt while a text field has focus", () => {
    expect(globalsCss).toContain("@media (max-width: 63.99rem)");
    expect(globalsCss).toMatch(
      /body:has\([\s\S]*?:focus\s*\)\s*:is\(\.v-bottom-nav, \.v-fab-stack, \.v-pwa-install-prompt\)\s*\{\s*display: none;/,
    );
  });

  it("keeps focused fields clear of the bottom edge", () => {
    expect(globalsCss).toContain("scroll-margin-block: 6rem");
  });
});
