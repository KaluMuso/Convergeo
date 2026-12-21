import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it, beforeEach } from "vitest";

import { flattenMessages } from "./catalog";
import {
  ENGLISH_PLACEHOLDER_PREFIX,
  isEnglishPlaceholder,
  stripEnglishPlaceholderPrefix,
  stripEnglishPlaceholdersInTree,
} from "./english-placeholder";
import englishPlaceholderSidecar from "./english-placeholder-sidecar.json";
import {
  clearMessageCache,
  getEnglishPlaceholderSidecar,
  loadNamespace,
  resolveMessage,
} from "./request";

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));
const PLACEHOLDER_PREFIX = ENGLISH_PLACEHOLDER_PREFIX;

function scanPlaceholderKeys(locale: "bem" | "nya"): string[] {
  const keys: string[] = [];
  for (const file of readdirSync(join(messagesRoot, locale)).filter((f) => f.endsWith(".json"))) {
    const namespace = file.replace(".json", "");
    const raw = JSON.parse(readFileSync(join(messagesRoot, locale, file), "utf8")) as Parameters<
      typeof flattenMessages
    >[0];
    for (const [key, value] of Object.entries(flattenMessages(raw))) {
      if (value.startsWith(PLACEHOLDER_PREFIX)) {
        keys.push(`${namespace}.${key}`);
      }
    }
  }
  return keys.sort();
}

describe("english placeholder prefix", () => {
  it("detects and strips the warning prefix", () => {
    const raw = "⚠ Hello, {name}!";
    expect(isEnglishPlaceholder(raw)).toBe(true);
    expect(stripEnglishPlaceholderPrefix(raw)).toBe("Hello, {name}!");
    expect(stripEnglishPlaceholdersInTree({ greeting: raw })).toEqual({
      greeting: "Hello, {name}!",
    });
  });

  it("sidecar lists every prefixed key on disk for bem and nya", () => {
    expect(getEnglishPlaceholderSidecar().issue).toBe(1382);
    expect(englishPlaceholderSidecar.bem).toEqual(scanPlaceholderKeys("bem"));
    expect(englishPlaceholderSidecar.nya).toEqual(scanPlaceholderKeys("nya"));
    expect(englishPlaceholderSidecar.bem.length).toBe(1322);
    expect(englishPlaceholderSidecar.nya.length).toBe(1322);
  });
});

describe("loadNamespace strips placeholders for vernacular locales only", () => {
  beforeEach(() => {
    clearMessageCache();
  });

  it("renders clean English for a prefixed bem string", async () => {
    const orders = await loadNamespace("bem", "orders");
    const invoiceTitle = (orders.invoice as { title?: string } | undefined)?.title;
    expect(invoiceTitle).toBe("Payment receipt (not a tax invoice)");
    expect(invoiceTitle).not.toContain("⚠");
    expect(await resolveMessage("bem", "app.name")).toBe("Convergeo");
  });

  it("shows escrow wording and no COD claim on the bem and nya delivery strip", async () => {
    for (const locale of ["bem", "nya"] as const) {
      const catalog = await loadNamespace(locale, "catalog");
      const message = (catalog.home as { serviceBar: { message: string } }).serviceBar.message;
      expect(message).toContain("escrow");
      expect(message).not.toMatch(/cash on delivery|K500/i);
      expect(message).not.toContain("⚠");
    }
  });

  it("hides the cash-on-delivery line on the bem and nya home banner", async () => {
    for (const locale of ["bem", "nya"] as const) {
      const catalog = await loadNamespace(locale, "catalog");
      const home = catalog.home as {
        hero: { escrowLine: string };
        trust: { escrow: string };
      };
      const banner = `${home.hero.escrowLine} ${home.trust.escrow}`;
      expect(banner).not.toMatch(/cash on delivery|pay cash when|pay when it arrives/i);
      expect(banner).not.toContain("⚠");
      expect(home.hero.escrowLine).toMatch(/Mobile Money/i);
      expect(home.trust.escrow).toMatch(/Held by Convergeo/);
    }
  });

  it("keeps services, events, and supplies off the pilot terms page", async () => {
    const banned = /services|events|supplies|événements|fournitures|服务|活动|供应/i;
    for (const locale of ["en", "fr", "zh"] as const) {
      const legal = await loadNamespace(locale, "legal");
      const body = (legal.terms as { sections: { marketplace: { body: string } } }).sections
        .marketplace.body;
      expect(body).not.toMatch(banned);
      expect(body.length).toBeGreaterThan(40);
    }
  });

  it("leaves en and fr untouched", async () => {
    const enCommon = await loadNamespace("en", "common");
    expect((enCommon.app as { name?: string }).name).toBe("Convergeo");
    const frOrders = await loadNamespace("fr", "orders");
    expect((frOrders.invoice as { title?: string }).title).toContain("pas une facture fiscale");
    expect((frOrders.invoice as { title?: string }).title).not.toMatch(/^⚠ /);
  });
});
