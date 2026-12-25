import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

// bg-primary is near-black in light mode and near-white in dark mode, so white text on it vanishes in dark mode
// and an unset text colour vanishes in both. Primary backgrounds use text-surface (or the primary-btn token).
function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (name === "node_modules" || name === ".next") return [];
    return statSync(p).isDirectory() ? files(p) : /\.tsx$/.test(name) ? [p] : [];
  });
}

describe("admin primary buttons", () => {
  it("never pair bg-primary with a fixed white text colour", () => {
    const bad = files(__dirname)
      .filter((f) => !/\.test\.tsx$/.test(f))
      .filter((f) =>
        /className="[^"]*\bbg-primary\b[^"]*\btext-white\b[^"]*"|className="[^"]*\btext-white\b[^"]*\bbg-primary\b[^"]*"/.test(
          readFileSync(f, "utf8"),
        ),
      );
    expect(bad).toEqual([]);
  });

  it("gives the hero variant preview button label a text colour", () => {
    const src = readFileSync(
      join(__dirname, "[locale]/merch/_components/HeroVariantPicker.tsx"),
      "utf8",
    );
    expect(src).toMatch(/bg-primary px-2 py-0\.5 text-xs text-surface/);
  });
});
