import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const repoRoot = join(dirname(fileURLToPath(import.meta.url)), "../../../../../../");

function collectScreenSources(dir: string, out: string[]): void {
  for (const name of readdirSync(dir)) {
    if (name === "node_modules" || name === ".next") {
      continue;
    }
    const path = join(dir, name);
    const stat = statSync(path);
    if (stat.isDirectory()) {
      collectScreenSources(path, out);
      continue;
    }
    if (!/\.(ts|tsx)$/.test(name) || /\.test\.(ts|tsx)$/.test(name)) {
      continue;
    }
    out.push(path);
  }
}

describe("customer and vendor screens avoid legacy demo category photos", () => {
  it("does not reference demo/categories in non-test app source", () => {
    const roots = [join(repoRoot, "apps/customer"), join(repoRoot, "apps/vendor")];
    const offenders: string[] = [];

    for (const root of roots) {
      const files: string[] = [];
      collectScreenSources(root, files);
      for (const file of files) {
        if (readFileSync(file, "utf8").includes("demo/categories")) {
          offenders.push(file.slice(repoRoot.length + 1));
        }
      }
    }

    expect(offenders).toEqual([]);
  });
});
