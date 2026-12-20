import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { flattenMessages } from "./catalog";
import { LOCALES } from "./locales";

/**
 * Until we fiscalise through ZRA Smart Invoice, no customer or vendor document is titled
 * "Invoice" or "Tax invoice" (King, 9 Dec; backend wording in #1337). Every document is a
 * "Payment receipt (not a tax invoice)".
 */
const RECEIPT_TITLE = "Payment receipt (not a tax invoice)";

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));
const repoRoot = join(fileURLToPath(new URL("../../..", import.meta.url)));

// Admin is staff-only; the rule covers customer and vendor UI strings.
const EXEMPT_NAMESPACES = new Set(["admin"]);

// The only "invoice" wording allowed: the receipt disclaimer and the ZRA product name.
const ALLOWED: Record<string, RegExp[]> = {
  en: [/not a tax invoice/gi, /Smart Invoice/g],
  bem: [/not a tax invoice/gi, /Smart Invoice/g],
  nya: [/not a tax invoice/gi, /Smart Invoice/g],
  fr: [/pas une facture fiscale/gi, /Smart Invoice/g],
  zh: [/非税务发票/g, /Smart Invoice/g],
  sw: [/not a tax invoice/gi, /Smart Invoice/g],
};

const FORBIDDEN: Record<string, RegExp> = {
  en: /invoic/i,
  bem: /invoic/i,
  nya: /invoic/i,
  fr: /tax\s+invoice|facture\s+fiscale|facture\s+TVA|\binvoices?\b/i,
  zh: /tax\s+invoice|\binvoices?\b|发票|开票/i,
  sw: /invoic|\bankara\b/i,
};

function namespacesOf(locale: string): string[] {
  return readdirSync(join(messagesRoot, locale))
    .filter((file) => file.endsWith(".json"))
    .map((file) => file.replace(".json", ""))
    .filter((namespace) => !EXEMPT_NAMESPACES.has(namespace));
}

function loadFlat(locale: string, namespace: string): Record<string, string> {
  const raw = JSON.parse(
    readFileSync(join(messagesRoot, locale, `${namespace}.json`), "utf8"),
  ) as Parameters<typeof flattenMessages>[0];
  return flattenMessages(raw);
}

function stripAllowed(locale: string, value: string): string {
  return (ALLOWED[locale] ?? []).reduce((text, pattern) => text.replace(pattern, ""), value);
}

describe("receipt wording: no Invoice / Tax invoice in customer or vendor UI strings", () => {
  for (const locale of LOCALES) {
    it(`${locale} message files never title a document Invoice or Tax invoice`, () => {
      const offenders: string[] = [];
      for (const namespace of namespacesOf(locale)) {
        for (const [key, value] of Object.entries(loadFlat(locale, namespace))) {
          if (typeof value === "string" && FORBIDDEN[locale]!.test(stripAllowed(locale, value))) {
            offenders.push(`${locale}/${namespace}:${key} = ${value}`);
          }
        }
      }
      expect(offenders).toEqual([]);
    });
  }

  it("en never contains the phrase 'Tax invoice' outside the disclaimer", () => {
    const offenders: string[] = [];
    for (const namespace of namespacesOf("en")) {
      for (const [key, value] of Object.entries(loadFlat("en", namespace))) {
        if (/tax\s+invoice/i.test(value.replace(/not a tax invoice/gi, ""))) {
          offenders.push(`en/${namespace}:${key}`);
        }
      }
    }
    expect(offenders).toEqual([]);
  });

  it("the order receipt block uses the receipt title in every locale", () => {
    expect(loadFlat("en", "orders")["invoice.title"]).toBe(RECEIPT_TITLE);
    for (const locale of ["bem", "nya"]) {
      expect(loadFlat(locale, "orders")["invoice.title"]).toBe(`⚠ ${RECEIPT_TITLE}`);
    }
    expect(loadFlat("fr", "orders")["invoice.title"]).toContain("pas une facture fiscale");
    expect(loadFlat("zh", "orders")["invoice.title"]).toContain("非税务发票");
  });

  it("customer and vendor source never hardcodes 'Tax invoice'", () => {
    const offenders: string[] = [];
    const walk = (dir: string): void => {
      for (const entry of readdirSync(dir)) {
        if (entry === "node_modules" || entry === ".next" || entry.startsWith(".")) {
          continue;
        }
        const full = join(dir, entry);
        if (statSync(full).isDirectory()) {
          walk(full);
          continue;
        }
        if (!/\.(tsx?|mdx?|json)$/.test(entry) || /\.test\.|\.spec\./.test(entry)) {
          continue;
        }
        const text = readFileSync(full, "utf8").replace(/not a tax invoice/gi, "");
        if (/tax\s+invoice/i.test(text)) {
          offenders.push(full.slice(repoRoot.length + 1));
        }
      }
    };
    walk(join(repoRoot, "apps", "customer"));
    walk(join(repoRoot, "apps", "vendor"));
    expect(offenders).toEqual([]);
  });
});
