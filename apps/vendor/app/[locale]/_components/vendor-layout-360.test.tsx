// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const read = (name: string) => readFileSync(join(here, name), "utf8");

describe("vendor layout 360px shell contracts", () => {
  it("exposes a skip target and mobile bottom padding on the shell main column", () => {
    const shell = read("vendor-shell.tsx");
    expect(shell).toContain("VENDOR_MAIN_CONTENT_ID");
    expect(shell).toContain("skipToContent");
    expect(shell).toContain("pb-[calc(4rem+env(safe-area-inset-bottom,0px))]");
    expect(shell).toContain("inline-flex min-h-11 min-w-11");
    expect(shell).toContain("overflow-x-hidden");
    // The outer wrapper holds the sticky header and sidebar: it must clip, not become a scroll container.
    expect(shell).toContain('className="flex min-h-dvh flex-col overflow-x-clip"');
    expect(shell).not.toContain('className="flex min-h-dvh flex-col overflow-x-hidden"');
  });

  it("collapses header chrome and enforces 44px-ish tap targets in nav hooks", () => {
    const nav = read("vendor-nav.tsx");
    expect(nav).toContain("min-h-11");
    expect(nav).toContain("focus-visible:shadow-focusRing");
    expect(read("business-switcher.tsx")).toContain("max-w-[6.75rem]");
    // Manage link must stay reachable on mobile (no sm-only visibility).
    expect(read("business-switcher.tsx")).not.toMatch(/className="hidden[^"]*sm:inline-flex"/);
  });

  it("ships sticky form actions above the bottom nav", () => {
    const page = read("vendor-page.tsx");
    expect(page).toContain("VendorStickyActions");
    expect(page).toContain("VENDOR_STICKY_ACTIONS_OFFSET");
    expect(page).toContain("max-lg:pb-24");
  });
});
