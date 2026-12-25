import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

// "text-primary-fg" is not a Tailwind colour in packages/ui, so the button text silently fell back to the
// page text colour (dark on dark in light mode, white on white in dark mode). Primary buttons use text-surface.
function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (name === "node_modules" || name === ".next") return [];
    return statSync(p).isDirectory() ? files(p) : /\.(tsx|ts)$/.test(name) ? [p] : [];
  });
}

describe("admin colour classes", () => {
  it("does not use the undefined text-primary-fg class", () => {
    const bad = files(__dirname)
      .filter((f) => !f.endsWith("no-undefined-colour-classes.test.ts"))
      .filter((f) => readFileSync(f, "utf8").includes("text-primary-fg"));
    expect(bad).toEqual([]);
  });
});
