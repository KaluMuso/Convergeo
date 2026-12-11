import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { flattenMessages } from "./catalog";
import { LOCALES } from "./locales";

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));

/** Pilot storefront copy must not reappear on customer marketing surfaces. */
const BANNED: RegExp[] = [
  /\bCOD\b/,
  /Nationwide pickup/i,
  /free delivery over K200/i,
  /\bMoMo\b/,
  /\bVergeo5\b/,
  /\bAirPods?\b/i,
  /Apple[- ]branded earbuds/i,
];

const CUSTOMER_NAMESPACES = new Set([
  "catalog",
  "checkout",
  "common",
  "legal",
  "marketing",
  "orders",
]);

function loadFlat(locale: string, namespace: string): Record<string, string> {
  const raw = JSON.parse(
    readFileSync(join(messagesRoot, locale, `${namespace}.json`), "utf8"),
  ) as Parameters<typeof flattenMessages>[0];
  return flattenMessages(raw);
}

describe("storefront truth: customer marketing i18n", () => {
  for (const locale of LOCALES) {
    it(`${locale} has no banned pilot claims in customer marketing namespaces`, () => {
      const offenders: string[] = [];
      for (const namespace of readdirSync(join(messagesRoot, locale)).filter((f) =>
        f.endsWith(".json"),
      )) {
        const ns = namespace.replace(".json", "");
        if (!CUSTOMER_NAMESPACES.has(ns)) continue;
        for (const [key, value] of Object.entries(loadFlat(locale, ns))) {
          if (typeof value !== "string") continue;
          // Functional checkout payment labels keep pay-on-delivery wording.
          if (ns === "checkout" && key.startsWith("checkout.payment.")) continue;
          if (ns === "orders" && /cod/i.test(key)) continue;
          for (const rule of BANNED) {
            if (rule.test(value)) {
              offenders.push(`${locale}/${ns}:${key} → ${value.slice(0, 80)}`);
            }
          }
        }
      }
      expect(offenders).toEqual([]);
    });
  }
});
