// @vitest-environment node
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { MARKETING_MAIN_SHELL_CLASS } from "./marketing-main-shell";

const repoRoot = join(dirname(fileURLToPath(import.meta.url)), "..");

const read = (relative: string) => readFileSync(join(repoRoot, relative), "utf8");

describe("marketing main shell (360px)", () => {
  it("exports safe-area and overflow guards", () => {
    expect(MARKETING_MAIN_SHELL_CLASS).toContain("safe-area-inset-left");
    expect(MARKETING_MAIN_SHELL_CLASS).toContain("overflow-x-hidden");
  });

  it("is used on lowest-scoring marketing routes in batch Q3-A", () => {
    for (const file of [
      "app/[locale]/(marketing)/about/page.tsx",
      "app/[locale]/(marketing)/book-a-visit/page.tsx",
      "app/[locale]/(marketing)/help/page.tsx",
      "app/[locale]/(marketing)/help/[slug]/page.tsx",
    ]) {
      expect(read(file)).toContain("MARKETING_MAIN_SHELL_CLASS");
    }
  });

  it("is used on the shared legal shell (batch Q3-B)", () => {
    expect(read("app/[locale]/(marketing)/legal/_components/legal-shell.tsx")).toContain(
      "MARKETING_MAIN_SHELL_CLASS",
    );
  });

  it("clips share page uses safe-area shell and labelled video", () => {
    const page = read("app/[locale]/clips/[id]/page.tsx");
    expect(page).toContain("safe-area-inset-left");
    expect(page).toContain('aria-label={t("a11y.playerLabel")}');
  });

  it("batch Q3-C marketing routes use MARKETING_MAIN_SHELL_CLASS", () => {
    for (const path of [
      "app/[locale]/(marketing)/contact/page.tsx",
      "app/[locale]/(marketing)/beta/page.tsx",
      "app/[locale]/(marketing)/sell/page.tsx",
    ]) {
      expect(read(path)).toContain("MARKETING_MAIN_SHELL_CLASS");
    }
  });

  it("clips feed states use safe-area padding at 360px", () => {
    expect(read("app/[locale]/clips/_components/feed-states.tsx")).toContain(
      "safe-area-inset-left",
    );
  });
});
