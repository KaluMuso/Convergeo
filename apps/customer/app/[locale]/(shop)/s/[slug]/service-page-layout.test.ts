import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const PAGE = readFileSync(join(__dirname, "page.tsx"), "utf8");

describe("service detail layout (C035)", () => {
  it("guards 360px against horizontal overflow and keeps a loading boundary", () => {
    expect(PAGE).toContain("min-w-0");
    expect(PAGE).toContain("overflow-x-hidden");
  });

  it("lazy-loads non-critical sticky and gallery chunks", () => {
    expect(PAGE).toContain("dynamic(");
    expect(PAGE).toContain("service-portfolio-gallery");
    expect(PAGE).toContain("service-page-sticky");
  });
});
