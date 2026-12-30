import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { flattenMessages } from "./catalog";
import { ENGLISH_PLACEHOLDER_PREFIX } from "./english-placeholder";
import frZhShopUncheckedSidecar from "./fr-zh-shop-unchecked-sidecar.json";

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));

/** Vendor app loads `vendor` and `auth` (see apps/vendor route message specs). */
const SHOP_APP_NAMESPACES = ["vendor", "auth"] as const;

function scanDraftPrefixKeys(locale: "fr" | "zh"): string[] {
  const keys: string[] = [];
  for (const namespace of SHOP_APP_NAMESPACES) {
    const raw = JSON.parse(
      readFileSync(join(messagesRoot, locale, `${namespace}.json`), "utf8"),
    ) as Parameters<typeof flattenMessages>[0];
    for (const [key, value] of Object.entries(flattenMessages(raw))) {
      if (value.startsWith(ENGLISH_PLACEHOLDER_PREFIX)) {
        keys.push(`${namespace}.${key}`);
      }
    }
  }
  return keys.sort();
}

function resolveSidecarKey(locale: "fr" | "zh", qualified: string): string {
  const [namespace, ...rest] = qualified.split(".");
  const raw = JSON.parse(
    readFileSync(join(messagesRoot, locale, `${namespace}.json`), "utf8"),
  ) as Parameters<typeof flattenMessages>[0];
  const flat = flattenMessages(raw);
  const leaf = rest.join(".");
  const value = flat[leaf];
  if (typeof value !== "string" || value.length === 0) {
    throw new Error(`Missing sidecar key ${locale}:${qualified}`);
  }
  return value;
}

describe("fr/zh shop-app draft prefix", () => {
  it("sidecar keys exist and no longer carry the on-disk draft prefix", () => {
    for (const qualified of frZhShopUncheckedSidecar.fr) {
      const value = resolveSidecarKey("fr", qualified);
      expect(value.startsWith(ENGLISH_PLACEHOLDER_PREFIX)).toBe(false);
    }
    for (const qualified of frZhShopUncheckedSidecar.zh) {
      const value = resolveSidecarKey("zh", qualified);
      expect(value.startsWith(ENGLISH_PLACEHOLDER_PREFIX)).toBe(false);
    }
  });

  it.each(["fr", "zh"] as const)(
    "%s vendor and auth values do not expose the translator ⚠ prefix on disk",
    (locale) => {
      expect(scanDraftPrefixKeys(locale)).toEqual([]);
    },
  );

  it("does not treat real warning copy in vendor as missing from the sidecar", () => {
    const zhVendor = JSON.parse(readFileSync(join(messagesRoot, "zh", "vendor.json"), "utf8")) as {
      profile?: { slug?: { onceWarning?: string } };
    };
    const warning = zhVendor.profile?.slug?.onceWarning ?? "";
    expect(warning.length).toBeGreaterThan(10);
    expect(warning.startsWith(ENGLISH_PLACEHOLDER_PREFIX)).toBe(false);
    expect(frZhShopUncheckedSidecar.zh).not.toContain("vendor.profile.slug.onceWarning");
  });
});
