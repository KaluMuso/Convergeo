import { describe, expect, it } from "vitest";

import { buildTranslationCatalog } from "./catalog";

describe("buildTranslationCatalog", () => {
  // This semantic/inventory integration assertion intentionally performs the actual 19 × 5
  // committed JSON imports. It is not a performance budget; deterministic performance and
  // concurrency are not asserted through wall-clock time here.
  it("covers every namespace with English as the source of truth", async () => {
    const catalog = await buildTranslationCatalog();

    // English is the source; it is not a "translatable" locale.
    expect(catalog.defaultLocale).toBe("en");
    expect(catalog.translatableLocales).not.toContain("en");
    expect(catalog.namespaces.length).toBeGreaterThan(0);

    const events = catalog.namespaces.find((ns) => ns.namespace === "events");
    expect(events).toBeDefined();
    expect(events?.totalKeys).toBeGreaterThan(0);

    // French + bem/nya events overlays exist (CCP-03e) → non-zero coverage.
    // legal now has a partial bem overlay (returns policy) → non-zero but below full coverage.
    // Coverage can never exceed the source key count.
    expect(events?.perLocale.fr).toBeGreaterThan(0);
    expect(events?.perLocale.bem).toBe(events?.totalKeys);
    expect(events?.perLocale.nya).toBe(events?.totalKeys);
    const legal = catalog.namespaces.find((ns) => ns.namespace === "legal");
    expect(legal?.perLocale.bem).toBeGreaterThan(0);
    expect(legal?.perLocale.bem).toBeLessThanOrEqual(legal?.totalKeys ?? 0);
    for (const locale of catalog.translatableLocales) {
      expect(events?.perLocale[locale]).toBeLessThanOrEqual(events?.totalKeys ?? 0);
    }
  }, 15_000);
});
