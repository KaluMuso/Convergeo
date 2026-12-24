import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

describe("shared clip page (C072)", () => {
  const source = readFileSync(join(__dirname, "page.tsx"), "utf8");

  it("labels the video player and listings region for assistive tech", () => {
    expect(source).toContain('aria-label={t("a11y.playerLabel")}');
    expect(source).toContain('aria-labelledby="clip-listings-heading"');
    expect(source).toContain("overflow-x-hidden");
  });

  it("ships a loading boundary", () => {
    expect(readFileSync(join(__dirname, "loading.tsx"), "utf8")).toContain("clip-detail-loading");
  });
});
