// @vitest-environment node
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import vendorMessages from "../../../packages/i18n/messages/en/vendor.json";
import { vendorTabTitle } from "../lib/page-title";

import { generateMetadata as analyticsMetadata } from "./[locale]/analytics/page";
import { generateMetadata as ordersMetadata } from "./[locale]/orders/page";

const VENDOR_APP = "Convergeo Vendor";
const APP_ROOT = fileURLToPath(new URL(".", import.meta.url));

function resolvedVendorTitle(segment: string | undefined): string {
  if (!segment?.trim()) return VENDOR_APP;
  return `${segment.trim()} · ${VENDOR_APP}`;
}

function assertSegment(segment: unknown) {
  expect(typeof segment).toBe("string");
  const text = (segment as string).trim();
  expect(text.length).toBeGreaterThan(0);
  const resolved = resolvedVendorTitle(text);
  expect(
    (resolved.match(new RegExp(VENDOR_APP, "gi")) ?? []).length,
    `doubled app name in ${resolved}`,
  ).toBe(1);
}

describe("vendor browser tab titles", () => {
  it("analytics and orders use heading segments without a baked-in app name", async () => {
    const analytics = await analyticsMetadata({ params: Promise.resolve({ locale: "en" }) });
    const orders = await ordersMetadata({
      params: Promise.resolve({ locale: "en" }),
      searchParams: Promise.resolve({}),
    });
    assertSegment(analytics.title);
    assertSegment(orders.title);
    expect(analytics.title).toBe(vendorTabTitle(vendorMessages.analytics.meta.title));
    expect(orders.title).toBe(vendorTabTitle(vendorMessages.queue.meta.title));
  });

  it("legacy meta.title strings in vendor.json strip to non-empty segments", () => {
    const samples = [
      vendorMessages.analytics.meta.title,
      vendorMessages.settings.meta.title,
      vendorMessages.listings.manage.meta.title,
    ];
    for (const raw of samples) {
      const segment = vendorTabTitle(raw);
      assertSegment(segment);
    }
  });

  it("every vendor page with generateMetadata imports the tab-title helper or sets a heading key", () => {
    const offenders: string[] = [];
    const queue = [join(APP_ROOT, "[locale]")];
    while (queue.length) {
      const dir = queue.pop()!;
      for (const entry of readdirSync(dir, { withFileTypes: true })) {
        const path = join(dir, entry.name);
        if (entry.isDirectory()) {
          if (entry.name === "_components" || entry.name === "node_modules") continue;
          queue.push(path);
        } else if (entry.name === "page.tsx" || entry.name === "layout.tsx") {
          const source = readFileSync(path, "utf8");
          if (!/generateMetadata/.test(source)) continue;
          // PR #2111 owns settings/page.tsx; omit from this contract until it merges.
          if (path.endsWith(`${join("[locale]", "settings", "page.tsx")}`)) continue;
          if (/title:\s*\w+\.meta\.title/.test(source) && !source.includes("vendorTabTitle")) {
            offenders.push(path.replace(APP_ROOT, ""));
          }
        }
      }
    }
    expect(offenders).toEqual([]);
  });
});
