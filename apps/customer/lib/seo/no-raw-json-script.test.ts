import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

/**
 * Structured data must go through JsonLdScript/serializeJsonLd, which escape `<`.
 * A hand-written `<script type="application/ld+json">` with JSON.stringify would not.
 */
describe("structured data is written only through JsonLdScript", () => {
  it("no app file writes an ld+json script by hand", () => {
    const roots = [
      join(__dirname, "..", "..", "app"),
      join(__dirname, "..", "..", "..", "vendor", "app"),
    ];
    const offenders: string[] = [];
    const walk = (dir: string): void => {
      for (const name of readdirSync(dir)) {
        if (name === "node_modules" || name === ".next") continue;
        const path = join(dir, name);
        if (statSync(path).isDirectory()) walk(path);
        else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name)) {
          const source = readFileSync(path, "utf8");
          if (
            /type=\{?["']application\/ld\+json/.test(source) ||
            /__html:\s*JSON\.stringify/.test(source)
          ) {
            offenders.push(path);
          }
        }
      }
    };
    for (const root of roots) {
      try {
        walk(root);
      } catch {
        // app folder not present
      }
    }
    expect(offenders).toEqual([]);
  });
});
