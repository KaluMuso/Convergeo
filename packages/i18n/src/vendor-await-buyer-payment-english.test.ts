import { beforeEach, describe, expect, it } from "vitest";

import enVendor from "../messages/en/vendor.json";
import { ENGLISH_PLACEHOLDER_PREFIX } from "./english-placeholder";
import { LOCALES } from "./locales";
import { clearMessageCache, loadNamespace } from "./request";

type Messages = { [key: string]: string | Messages };

function readString(messages: Messages, dottedKey: string): string {
  let node: string | Messages | undefined = messages;
  for (const part of dottedKey.split(".")) {
    if (typeof node !== "object" || node === null) {
      throw new Error(`Missing vendor message key: ${dottedKey}`);
    }
    node = node[part];
  }
  if (typeof node !== "string") {
    throw new Error(`Missing vendor message key: ${dottedKey}`);
  }
  return node;
}

/** #2280 strings: French and Chinese drafts stay out of vendor.json until reviewed. */
const AWAIT_BUYER_PAYMENT_KEYS = [
  "orders.guide.steps.awaitBuyerPayment.title",
  "orders.guide.steps.awaitBuyerPayment.body",
  "queue.nextStep.awaitBuyerPayment",
] as const;

const ENGLISH_BY_KEY: Record<(typeof AWAIT_BUYER_PAYMENT_KEYS)[number], string> = {
  "orders.guide.steps.awaitBuyerPayment.title": enVendor.orders.guide.steps.awaitBuyerPayment.title,
  "orders.guide.steps.awaitBuyerPayment.body": enVendor.orders.guide.steps.awaitBuyerPayment.body,
  "queue.nextStep.awaitBuyerPayment": enVendor.queue.nextStep.awaitBuyerPayment,
};

describe("vendor awaitBuyerPayment copy (#2280)", () => {
  beforeEach(() => {
    clearMessageCache();
  });

  it.each(LOCALES)(
    "%s renders English awaitBuyerPayment strings (no raw keys, no ⚠)",
    async (locale) => {
      const vendorMessages = (await loadNamespace(locale, "vendor")) as Messages;

      for (const key of AWAIT_BUYER_PAYMENT_KEYS) {
        const text = readString(vendorMessages, key);
        expect(text).toBe(ENGLISH_BY_KEY[key]);
        expect(text.startsWith(ENGLISH_PLACEHOLDER_PREFIX)).toBe(false);
        expect(text).not.toContain("awaitBuyerPayment");
      }
    },
  );
});
