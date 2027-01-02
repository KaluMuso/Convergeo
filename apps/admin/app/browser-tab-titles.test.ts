// @vitest-environment node
import { describe, expect, it } from "vitest";

import adminMessages from "../../../packages/i18n/messages/en/admin.json";
import { adminNavPageMetadata } from "../lib/admin-page-metadata";

const ADMIN_APP = "Convergeo Admin";

function resolvedAdminTitle(segment: string | undefined): string {
  if (!segment?.trim()) return ADMIN_APP;
  return `${segment.trim()} · ${ADMIN_APP}`;
}

describe("admin browser tab titles", () => {
  it("nav labels resolve to a single app name in the simulated document title", async () => {
    const nav = adminMessages.nav as unknown as Record<string, string>;
    const keys = ["orders", "intake", "clips", "kyc", "catalog"] as const;
    for (const key of keys) {
      expect(nav[key]?.trim().length ?? 0).toBeGreaterThan(0);
      const meta = await adminNavPageMetadata("en", key);
      const segment = String(meta.title ?? "").trim();
      expect(segment.length).toBeGreaterThan(0);
      const resolved = resolvedAdminTitle(segment);
      expect((resolved.match(/Convergeo Admin/gi) ?? []).length).toBe(1);
      expect(segment).not.toContain("— Convergeo Admin");
    }
  });
});
