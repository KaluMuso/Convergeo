// packages/ui is not in Tailwind's auto scan, so a utility used only inside a shared
// component is missing from an app's CSS unless that app scans the folder. Each app must
// scan the whole of packages/ui/src (not a hand-kept list), so a new shared file can't be
// missed; a shared file that exists must also be reachable by that scan.
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const SCAN = '@source "../../../packages/ui/src";';
const MUST_EXIST = [
  "checkbox.tsx",
  "radio.tsx",
  "switch.tsx",
  "select.tsx",
  "field-styles.ts",
  "theme-preference.tsx",
  "whatsapp-opt-in-field.tsx",
];

describe("Tailwind scans all of packages/ui/src in every app", () => {
  for (const app of ["customer", "vendor", "admin"]) {
    const css = readFileSync(resolve(__dirname, `../../../apps/${app}/app/globals.css`), "utf8");

    it(`${app} globals.css scans the whole shared folder`, () => {
      expect(css).toContain(SCAN);
    });

    it(`${app} globals.css does not skip real component files`, () => {
      const excludes = [...css.matchAll(/@source not "([^"]+)";/g)].map((m) => m[1]);
      for (const pattern of excludes) {
        expect(pattern).toMatch(/\.\{test,stories,spec\}\.|__snapshots__/);
      }
    });
  }

  it("the files the scan is relied on for still exist", () => {
    for (const file of MUST_EXIST) {
      expect(existsSync(resolve(__dirname, file))).toBe(true);
    }
  });
});

// Reading globals.css can still pass when a @source line is commented out, so also compile
// each app's CSS the way the build does and check classes that only shared files use.
const CANARIES = [
  ".size-8", // accent dots (theme-preference.tsx)
  ".ps-8", // consent field indent (whatsapp-opt-in-field.tsx)
  ".animate-spin", // button spinner (button.tsx)
  ".accent-\\[var\\(--primary\\)\\]", // theme radios (theme-preference.tsx)
];

describe("each app's compiled CSS contains the shared-only utilities", () => {
  for (const app of ["customer", "vendor", "admin"]) {
    it(`${app}`, async () => {
      const appDir = resolve(__dirname, `../../../apps/${app}`);
      const appRequire = createRequire(resolve(appDir, "package.json"));
      const postcss = appRequire("postcss") as typeof import("postcss");
      const tailwind = appRequire("@tailwindcss/postcss") as (
        opts?: object,
      ) => import("postcss").Plugin;
      const file = resolve(appDir, "app/globals.css");
      const out = await postcss([tailwind({ base: appDir })]).process(readFileSync(file, "utf8"), {
        from: file,
      });
      for (const canary of CANARIES) {
        expect(out.css, `${app} is missing ${canary}`).toContain(canary);
      }
    }, 120_000);
  }
});
