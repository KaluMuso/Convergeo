// packages/ui is not in Tailwind's auto scan, so a utility used only inside a shared
// component is missing from an app's CSS unless that app scans the folder. Each app must
// scan the whole of packages/ui/src (not a hand-kept list), so a new shared file can't be
// missed; a shared file that exists must also be reachable by that scan.
import { existsSync, readFileSync } from "node:fs";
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
