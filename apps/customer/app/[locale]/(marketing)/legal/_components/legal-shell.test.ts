// @vitest-environment node
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const shell = readFileSync(join(here, "legal-shell.tsx"), "utf8");

describe("LegalShell 360px", () => {
  it("uses the marketing main shell and accessible TOC links", () => {
    expect(shell).toContain("MARKETING_MAIN_SHELL_CLASS");
    expect(shell).toContain("min-h-11");
    expect(shell).toContain("focus-visible:shadow-focusRing");
    expect(shell).toContain('id="marketing-main"');
  });
});
