import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { flattenMessages } from "./catalog";
import { LOCALES } from "./locales";

const CUSTOMER_LOCALES = ["en", "fr", "zh", "bem", "nya"] as const;

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));
const repoRoot = join(fileURLToPath(new URL("../../..", import.meta.url)));

const LEGACY_BRAND = /Vergeo5/;

/** Customer + vendor UI namespaces; admin strings are staff-facing but still use the public wordmark. */
function namespacesOf(locale: string): string[] {
  return readdirSync(join(messagesRoot, locale))
    .filter((file) => file.endsWith(".json"))
    .map((file) => file.replace(".json", ""));
}

function loadFlat(locale: string, namespace: string): Record<string, string> {
  const raw = JSON.parse(
    readFileSync(join(messagesRoot, locale, `${namespace}.json`), "utf8"),
  ) as Parameters<typeof flattenMessages>[0];
  return flattenMessages(raw);
}

const CUSTOMER_SOURCE_ROOTS = [
  join(repoRoot, "apps", "customer"),
  join(repoRoot, "apps", "vendor"),
  join(repoRoot, "apps", "admin", "app"),
  join(repoRoot, "services", "api", "app"),
  join(repoRoot, "apps", "customer", "content", "help"),
] as const;

const SOURCE_FILE_SKIP = new Set([
  "services/api/app/main.py",
  "services/api/app/__init__.py",
  "services/api/app/core/sentry.py",
  "services/api/app/routers/internal_sentry_test.py",
]);

const SOURCE_SKIP = [
  "/node_modules/",
  "/.next/",
  "/(dev)/",
  "observability/sentry-test",
  ".test.",
  ".spec.",
  "__snapshots__",
];

function shouldScanSource(rel: string): boolean {
  return !SOURCE_SKIP.some((segment) => rel.includes(segment));
}

describe("brand wordmark: customer-facing copy uses Convergeo, not Vergeo5", () => {
  for (const locale of CUSTOMER_LOCALES) {
    it(`${locale} i18n values do not contain Vergeo5`, () => {
      const offenders: string[] = [];
      for (const namespace of namespacesOf(locale)) {
        for (const [key, value] of Object.entries(loadFlat(locale, namespace))) {
          if (typeof value === "string" && LEGACY_BRAND.test(value)) {
            offenders.push(`${locale}/${namespace}:${key}`);
          }
        }
      }
      expect(offenders).toEqual([]);
    });
  }

  it("customer-facing source trees do not hardcode Vergeo5", () => {
    const offenders: string[] = [];

    const scanFile = (full: string): void => {
      const rel = relative(repoRoot, full);
      if (!shouldScanSource(rel) || SOURCE_FILE_SKIP.has(rel)) {
        return;
      }
      if (!/\.(tsx?|mdx?|json|py|html|snap)$/.test(full)) {
        return;
      }
      const text = readFileSync(full, "utf8");
      if (LEGACY_BRAND.test(text)) {
        offenders.push(rel);
      }
    };

    const walk = (dir: string): void => {
      if (!statSync(dir).isDirectory()) {
        scanFile(dir);
        return;
      }
      for (const entry of readdirSync(dir)) {
        if (entry === "node_modules" || entry === ".next" || entry.startsWith(".")) {
          continue;
        }
        const full = join(dir, entry);
        if (statSync(full).isDirectory()) {
          walk(full);
        } else {
          scanFile(full);
        }
      }
    };

    for (const root of CUSTOMER_SOURCE_ROOTS) {
      walk(root);
    }

    expect(offenders).toEqual([]);
  });
});
