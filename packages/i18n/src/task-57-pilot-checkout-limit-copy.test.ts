import { describe, expect, it } from "vitest";

import { stripEnglishPlaceholderPrefix } from "./english-placeholder";
import checkoutBem from "../messages/bem/checkout.json";
import checkoutEn from "../messages/en/checkout.json";
import checkoutFr from "../messages/fr/checkout.json";
import checkoutNya from "../messages/nya/checkout.json";
import checkoutZh from "../messages/zh/checkout.json";

type CheckoutMessages = {
  cart: { pilotOrderLimit: string };
  checkout: { payment: { pilotOrderLimit: string } };
};

const locales: {
  id: string;
  messages: CheckoutMessages;
  stripPrefix?: boolean;
  forbid: RegExp;
  require: RegExp[];
}[] = [
  {
    id: "en",
    messages: checkoutEn,
    forbid: /\ba single order\b/i,
    require: [/checkout/i, /all shops/i],
  },
  {
    id: "bem",
    messages: checkoutBem,
    stripPrefix: true,
    forbid: /\ba single order\b/i,
    require: [/checkout/i, /all shops/i],
  },
  {
    id: "nya",
    messages: checkoutNya,
    stripPrefix: true,
    forbid: /\ba single order\b/i,
    require: [/checkout/i, /all shops/i],
  },
  {
    id: "fr",
    messages: checkoutFr,
    forbid: /une seule commande/i,
    require: [/passage en caisse/i, /boutiques/i],
  },
  {
    id: "zh",
    messages: checkoutZh,
    forbid: /单笔订单/,
    require: [/结账/, /店铺/],
  },
];

function pilotTemplates(messages: CheckoutMessages, stripPrefix: boolean): string[] {
  const raw = [messages.cart.pilotOrderLimit, messages.checkout.payment.pilotOrderLimit];
  return stripPrefix ? raw.map(stripEnglishPlaceholderPrefix) : raw;
}

describe("TASK 57 — pilot checkout cap copy (all locales)", () => {
  it.each(locales)(
    "$id describes the whole checkout across all shops, not a single order",
    ({ messages, stripPrefix, forbid, require }) => {
      for (const template of pilotTemplates(messages, stripPrefix ?? false)) {
        expect(template).toContain("{limit}");
        expect(template).not.toMatch(forbid);
        for (const pattern of require) {
          expect(template).toMatch(pattern);
        }
      }
    },
  );
});
