// @vitest-environment node
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import {
  adminKeyToJsonPath,
  auditAdminI18n,
  collectAdminUsedKeys,
  findMissingRefs,
  loadCatalog,
  MIN_ADMIN_I18N_KEYS,
  parseMessageRef,
  type MessageRef,
} from "./admin-i18n-key-audit";

const MESSAGES_ROOT = join(
  dirname(fileURLToPath(import.meta.url)),
  "../../../packages/i18n/messages",
);

describe("admin i18n key audit", () => {
  it("maps qualified admin keys onto admin.json paths", () => {
    expect(adminKeyToJsonPath("admin.askAudit.filters.flaggedOnly")).toBe(
      "askAudit.filters.flaggedOnly",
    );
    expect(adminKeyToJsonPath("admin.config.nav.categories")).toBe("config.nav.categories");
  });

  it("covers ConfigPageShell tab labels and config page title keys", () => {
    const catalogs = {
      admin: loadCatalog(MESSAGES_ROOT, "admin", "en"),
      services: loadCatalog(MESSAGES_ROOT, "services", "en"),
    };
    const { keys } = collectAdminUsedKeys(catalogs);
    const has = (ref: MessageRef) =>
      [...keys].some((k) => k.catalog === ref.catalog && k.path === ref.path);
    expect(has(parseMessageRef("admin.config", "nav.categories"))).toBe(true);
    expect(has(parseMessageRef("admin.config", "categories.title"))).toBe(true);
    expect(has(parseMessageRef("admin.askAudit", "filters.flaggedOnly"))).toBe(true);
    expect(has(parseMessageRef("admin.askAudit", "emptyFlagged"))).toBe(true);
    expect(has(parseMessageRef("admin.askAudit", "rules.price_below_category_floor"))).toBe(true);
  });

  it("has no missing EN messages for statically used keys (CI gate)", () => {
    const result = auditAdminI18n(MESSAGES_ROOT);
    expect(
      result.unsupportedTemplates,
      `add expandTemplate support for:\n${result.unsupportedTemplates.join("\n")}`,
    ).toEqual([]);
    expect(
      result.used.size,
      `extractor sanity (scanned ${result.filesScanned} files)`,
    ).toBeGreaterThan(MIN_ADMIN_I18N_KEYS);
    expect(
      result.missingEn,
      `missing EN keys (scanned ${result.filesScanned} files, ${result.used.size} keys)`,
    ).toEqual([]);
  });

  it("keeps FR and ZH in parity for the same used keys", () => {
    const result = auditAdminI18n(MESSAGES_ROOT);
    expect(result.missingFr, "missing FR keys for used admin strings").toEqual([]);
    expect(result.missingZh, "missing ZH keys for used admin strings").toEqual([]);
  });

  it("fails closed when a key is absent from the catalog", () => {
    const missing = findMissingRefs(
      [parseMessageRef("admin.config", "nav.definitely_missing_key")],
      "en",
      MESSAGES_ROOT,
    );
    expect(missing).toHaveLength(1);
  });
});
