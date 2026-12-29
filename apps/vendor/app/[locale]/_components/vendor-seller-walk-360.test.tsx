// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const read = (name: string) => readFileSync(join(here, name), "utf8");

describe("vendor seller walk task 26 — 360px layout contracts", () => {
  it("1. home modules reserve space above the sticky order dock", () => {
    const modules = read("../orders/_components/home-modules/vendor-home-modules.tsx");
    const chrome = readFileSync(join(here, "../../../lib/vendor-chrome.ts"), "utf8");
    expect(chrome).toContain("VENDOR_HOME_ORDER_DOCK_CLEARANCE");
    expect(modules).toContain("VENDOR_HOME_ORDER_DOCK_CLEARANCE");
    expect(modules).toContain("max-lg:pb-[var(--vendor-home-order-dock-clearance)]");
  });

  it("2. shop profile landmark validation scrolls into view with a visible error", () => {
    const picker = read("location-picker/location-picker.tsx");
    expect(picker).toContain("scroll-mt-24");
    expect(picker).toContain("focusLandmarkField");
    expect(picker).toContain("landmarkError");
    expect(picker).toContain('data-testid="vendor-profile-landmark-field"');
  });

  it("3. order cards keep the title readable beside the action button at 360px", () => {
    const card = read("../orders/_components/order-card.tsx");
    expect(card).toContain("flex flex-col gap-3 sm:flex-row");
    expect(card).toContain("line-clamp-2");
    expect(card).toContain("w-full shrink-0 px-3 text-sm sm:w-auto");
  });

  it("4. return accept failures surface on the card and in the confirm sheet", () => {
    const queue = readFileSync(join(here, "../returns/_components/returns-queue.tsx"), "utf8");
    expect(queue).toContain("returns-action-error");
    expect(queue).toContain("returns-confirm-error");
    expect(queue).toContain('aria-live="assertive"');
    expect(queue).not.toMatch(/<header[\s\S]*actionError[\s\S]*<\/header>/);
  });
});
