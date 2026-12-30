import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { beforeEach, describe, expect, it } from "vitest";

import { ENGLISH_PLACEHOLDER_PREFIX } from "./english-placeholder";
import englishPlaceholderSidecar from "./english-placeholder-sidecar.json";
import { clearMessageCache, loadNamespace } from "./request";

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));

function ordersLeaf(locale: string, dotted: string): string | undefined {
  const raw = JSON.parse(readFileSync(join(messagesRoot, locale, "orders.json"), "utf8")) as Record<
    string,
    unknown
  >;
  let node: unknown = raw;
  for (const part of dotted.split(".")) {
    if (typeof node !== "object" || node === null) return undefined;
    node = (node as Record<string, unknown>)[part];
  }
  return typeof node === "string" ? node : undefined;
}

function runtimeOrdersLeaf(locale: string, dotted: string): Promise<string> {
  const parts = dotted.split(".");
  return loadNamespace(locale as "en", "orders").then((orders) => {
    let node: unknown = orders;
    for (const part of parts) {
      node = (node as Record<string, unknown>)[part];
    }
    return node as string;
  });
}

const EN_PICKUP_HELP = ordersLeaf("en", "help.beforePickupCollect")!;
const EN_IN_TRANSIT_TITLE = ordersLeaf("en", "detail.actionsTitleInTransit")!;

const BUYER_SCREEN_KEYS = ["help.beforePickupCollect", "detail.actionsTitleInTransit"] as const;

describe("order buyer screen i18n keys", () => {
  beforeEach(() => {
    clearMessageCache();
  });

  it.each(["en", "fr", "zh", "bem", "nya"] as const)(
    "runtime orders messages for %s show English buyer copy without the ⚠ prefix",
    async (locale) => {
      for (const dotted of BUYER_SCREEN_KEYS) {
        const value = await runtimeOrdersLeaf(locale, dotted);
        const enValue =
          dotted === "help.beforePickupCollect" ? EN_PICKUP_HELP : EN_IN_TRANSIT_TITLE;
        expect(value).toBe(enValue);
        expect(value.startsWith(ENGLISH_PLACEHOLDER_PREFIX)).toBe(false);
        expect(value).not.toMatch(/^orders\./);
      }
    },
  );

  it.each([
    ["fr", "help.beforePickupCollect"],
    ["fr", "detail.actionsTitleInTransit"],
    ["zh", "help.beforePickupCollect"],
    ["zh", "detail.actionsTitleInTransit"],
  ] as const)(
    "keeps orders.%s out of %s locale files until a fluent speaker checks the draft",
    (locale, dotted) => {
      expect(ordersLeaf(locale, dotted)).toBeUndefined();
    },
  );

  it.each([
    ["bem", "help.beforePickupCollect"],
    ["bem", "detail.actionsTitleInTransit"],
    ["nya", "help.beforePickupCollect"],
    ["nya", "detail.actionsTitleInTransit"],
  ] as const)("marks %s orders.%s as English placeholder pending review", (locale, dotted) => {
    const value = ordersLeaf(locale, dotted)!;
    expect(value.startsWith(ENGLISH_PLACEHOLDER_PREFIX)).toBe(true);
    expect(value.slice(ENGLISH_PLACEHOLDER_PREFIX.length)).toBe(
      dotted === "help.beforePickupCollect" ? EN_PICKUP_HELP : EN_IN_TRANSIT_TITLE,
    );
    expect(englishPlaceholderSidecar[locale]).toContain(`orders.${dotted}`);
  });
});
