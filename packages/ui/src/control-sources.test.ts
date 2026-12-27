// packages/ui is not in Tailwind's auto scan, so every shared form control needs an
// explicit @source in each app, or its checked/disabled/invalid utilities are missing.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const CONTROLS = [
  "checkbox.tsx",
  "radio.tsx",
  "switch.tsx",
  "select.tsx",
  "textarea.tsx",
  "input.tsx",
  "otp-field.tsx",
  "search-field.tsx",
  "tabs.tsx",
  "form-field.tsx",
  "field-styles.ts",
];

describe("shared form controls are scanned by Tailwind in every app", () => {
  for (const app of ["customer", "vendor", "admin"]) {
    it(`${app} globals.css has an @source for each control`, () => {
      const css = readFileSync(resolve(__dirname, `../../../apps/${app}/app/globals.css`), "utf8");
      for (const file of CONTROLS) {
        expect(css).toContain(`@source "../../../packages/ui/src/${file}";`);
      }
    });
  }
});
