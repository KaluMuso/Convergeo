import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { ENGLISH_PLACEHOLDER_PREFIX } from "./english-placeholder";
import englishPlaceholderSidecar from "./english-placeholder-sidecar.json";

const messagesRoot = join(fileURLToPath(new URL("../messages", import.meta.url)));

function ordersLeaf(locale: string, dotted: string): string {
  const raw = JSON.parse(readFileSync(join(messagesRoot, locale, "orders.json"), "utf8")) as Record<
    string,
    unknown
  >;
  let node: unknown = raw;
  for (const part of dotted.split(".")) {
    node = (node as Record<string, unknown>)[part];
  }
  return node as string;
}

const EN_PICKUP_HELP = ordersLeaf("en", "help.beforePickupCollect");
const EN_IN_TRANSIT_TITLE = ordersLeaf("en", "detail.actionsTitleInTransit");

describe("order buyer screen i18n keys", () => {
  it.each([
    ["fr", "help.beforePickupCollect"],
    ["fr", "detail.actionsTitleInTransit"],
    ["zh", "help.beforePickupCollect"],
    ["zh", "detail.actionsTitleInTransit"],
  ] as const)("keeps a native %s translation for orders.%s", (locale, dotted) => {
    const value = ordersLeaf(locale, dotted);
    const enValue = ordersLeaf("en", dotted);
    expect(value).toBeTruthy();
    expect(value).not.toBe(enValue);
    expect(value.startsWith(ENGLISH_PLACEHOLDER_PREFIX)).toBe(false);
  });

  it.each([
    ["bem", "help.beforePickupCollect"],
    ["bem", "detail.actionsTitleInTransit"],
    ["nya", "help.beforePickupCollect"],
    ["nya", "detail.actionsTitleInTransit"],
  ] as const)("marks %s orders.%s as English placeholder pending review", (locale, dotted) => {
    const value = ordersLeaf(locale, dotted);
    expect(value.startsWith(ENGLISH_PLACEHOLDER_PREFIX)).toBe(true);
    expect(value.slice(ENGLISH_PLACEHOLDER_PREFIX.length)).toBe(
      dotted === "help.beforePickupCollect" ? EN_PICKUP_HELP : EN_IN_TRANSIT_TITLE,
    );
    expect(englishPlaceholderSidecar[locale]).toContain(`orders.${dotted}`);
  });
});
