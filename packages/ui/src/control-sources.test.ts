// packages/ui is not in Tailwind's auto scan, so a utility used only inside a shared
// component is missing from an app's CSS unless that app scans the folder. Each app must
// scan the whole of packages/ui/src (not a hand-kept list), so a new shared file can't be
// missed. The check asks Tailwind itself which sources the app's globals.css registers, so
// a commented-out or mistyped @source line fails here.
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";

import { compile } from "tailwindcss";
import { describe, expect, it } from "vitest";

const UI_SRC = resolve(__dirname);
const MUST_EXIST = [
  "checkbox.tsx",
  "radio.tsx",
  "switch.tsx",
  "select.tsx",
  "field-styles.ts",
  "theme-preference.tsx",
  "whatsapp-opt-in-field.tsx",
];

async function sourcesOf(app: string) {
  const file = resolve(__dirname, `../../../apps/${app}/app/globals.css`);
  const result = await compile(readFileSync(file, "utf8"), {
    base: dirname(file),
    loadStylesheet: async (id, base) => {
      const path = id.startsWith("@vergeo/ui/")
        ? resolve(__dirname, "..", id.replace("@vergeo/ui/", "src/"))
        : createRequire(resolve(base, "noop.js")).resolve(
            id.endsWith(".css") ? id : `${id}/index.css`,
          );
      return { path, base: dirname(path), content: readFileSync(path, "utf8") };
    },
  });
  return result.sources.map((source) => ({
    negated: source.negated,
    pattern: source.pattern,
    path: resolve(source.base, source.pattern),
  }));
}

describe("Tailwind scans all of packages/ui/src in every app", () => {
  for (const app of ["customer", "vendor", "admin"]) {
    it(`${app} scans the whole shared folder`, async () => {
      const sources = await sourcesOf(app);
      expect(sources.some((source) => !source.negated && source.path === UI_SRC)).toBe(true);
    });

    it(`${app} only excludes tests, stories and snapshots`, async () => {
      const excluded = (await sourcesOf(app)).filter((source) => source.negated);
      for (const source of excluded) {
        expect(source.pattern).toMatch(/\.\{test,stories,spec\}\.|__snapshots__/);
      }
    });
  }

  it("the files the scan is relied on for still exist", () => {
    for (const file of MUST_EXIST) {
      expect(existsSync(resolve(UI_SRC, file))).toBe(true);
    }
  });
});
