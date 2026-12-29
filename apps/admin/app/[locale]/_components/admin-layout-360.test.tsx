// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const read = (name: string) => readFileSync(join(here, name), "utf8");

describe("admin layout 360px shell contracts", () => {
  it("clips horizontal overflow and keeps the main column shrinkable", () => {
    const shell = read("admin-shell.tsx");
    expect(shell).toContain("min-w-0 max-w-full flex-1 overflow-x-clip overflow-y-auto");
    expect(shell).toContain('data-testid="admin-mobile-nav"');
    expect(shell).toContain('data-testid="admin-mobile-quick-links"');
    // Desktop sidebar is deliberately hidden below lg; phones use the sheet menu.
    expect(shell).toMatch(/hidden[\s\S]*lg:block lg:w-56/);
  });

  it("stacks the mobile menu and quick links with 44px tap targets", () => {
    const shell = read("admin-shell.tsx");
    expect(shell).toContain("min-h-11 w-full");
    expect(shell).toContain("flex-col gap-2");
    expect(shell).toContain("flex-wrap gap-2");
  });

  it("uses overflow-x-clip on page shells so sticky bars keep the main scroll ancestor", () => {
    const files = [
      "admin-page.tsx",
      "../kyc/_components/KycQueue.tsx",
      "../orders/_components/OrderSearch.tsx",
      "admin-list-kit/AdminListTableShell.tsx",
    ];
    for (const file of files) {
      const src = read(file);
      expect(src, file).toContain("overflow-x-clip");
      expect(src, file).not.toContain("overflow-x-hidden");
    }
    expect(read("../config/_components/ConfigPageShell.tsx")).toContain(
      'data-testid="config-glass-sticky-nav"',
    );
    expect(read("../kyc/_components/KycReviewDetail.tsx")).toContain(
      'data-testid="kyc-sticky-actions"',
    );
  });

  it("guards order list, KYC queue and shared table shells at narrow widths", () => {
    expect(read("../orders/_components/OrderSearch.tsx")).toContain('data-testid="orders-search"');
    expect(read("../orders/_components/OrderSearch.tsx")).toContain("overflow-x-clip");
    expect(read("../kyc/_components/KycQueue.tsx")).toContain('data-testid="kyc-queue-page"');
    expect(read("admin-list-kit/AdminListTableShell.tsx")).toContain("overflow-x-auto");
    expect(read("admin-list-kit/AdminListTableShell.tsx")).toContain("md:hidden");
    expect(read("admin-page.tsx")).toContain("overflow-x-clip");
    expect(read("admin-list-kit/AdminListTableShell.tsx")).toContain("overflow-x-clip");
    expect(read("../../globals.css")).toContain(".admin-main");
    expect(read("../../globals.css")).toMatch(/\.admin-main[\s\S]*max-width: 100%/);
  });

  it("keeps the KYC approval dialog within the phone viewport", () => {
    const dialog = read("../kyc/_components/KycReviewDialog.tsx");
    expect(dialog).toContain('width: "min(100% - 2rem, 44rem)"');
    expect(dialog).toContain("min-h-11");
  });
});
