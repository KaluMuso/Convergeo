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
    const bemKeys = scanPlaceholderKeys("bem");
    const nyaKeys = scanPlaceholderKeys("nya");
    expect(getEnglishPlaceholderSidecar().issue).toBe(1384);
    expect(englishPlaceholderSidecar.bem).toEqual(bemKeys);
    expect(englishPlaceholderSidecar.nya).toEqual(nyaKeys);
    expect(englishPlaceholderSidecar.bem.length).toBe(1212);
    expect(englishPlaceholderSidecar.nya.length).toBe(1212);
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

  it("leaves en and fr untouched", async () => {
    const enCommon = await loadNamespace("en", "common");
    expect((enCommon.app as { name?: string }).name).toBe("Convergeo");
    const frOrders = await loadNamespace("fr", "orders");
    expect((frOrders.invoice as { title?: string }).title).toContain("pas une facture fiscale");
    expect((frOrders.invoice as { title?: string }).title).not.toMatch(/^⚠ /);
  });
});
