import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

describe("returns route states (C015)", () => {
  it("ships loading and error boundaries beside the page", () => {
    const dir = __dirname;
    for (const file of ["loading.tsx", "error.tsx", "page.tsx"]) {
      expect(readFileSync(join(dir, file), "utf8").length).toBeGreaterThan(10);
    }
  });
});
