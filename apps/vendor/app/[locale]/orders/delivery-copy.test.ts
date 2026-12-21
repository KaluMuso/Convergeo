import { describe, expect, it } from "vitest";

import bem from "../../../../../packages/i18n/messages/bem/vendor.json";
import en from "../../../../../packages/i18n/messages/en/vendor.json";
import fr from "../../../../../packages/i18n/messages/fr/vendor.json";
import nya from "../../../../../packages/i18n/messages/nya/vendor.json";
import zh from "../../../../../packages/i18n/messages/zh/vendor.json";

function awaitDeliveryBody(messages: unknown): string {
  const root = messages as Record<string, unknown>;
  const stack: unknown[] = [root];
  while (stack.length > 0) {
    const node = stack.pop();
    if (node && typeof node === "object") {
      const record = node as Record<string, unknown>;
      const hit = record.awaitDelivery as { body?: string } | undefined;
      if (hit && typeof hit.body === "string") return hit.body;
      stack.push(...Object.values(record));
    }
  }
  throw new Error("awaitDelivery copy not found");
}

function waitingForRiderCopy(messages: unknown): { title: string; body: string; hint: string } {
  const root = messages as {
    orders: {
      guide: {
        steps: {
          waitingForRider: { title: string; body: string };
          awaitDelivery: { title: string };
        };
      };
    };
    queue: { nextStep: { waitingForRider: string; awaitDelivery: string } };
  };
  return {
    title: root.orders.guide.steps.waitingForRider.title,
    body: root.orders.guide.steps.waitingForRider.body,
    hint: root.queue.nextStep.waitingForRider,
  };
}

describe("shop 'on the way with the rider' guidance", () => {
  // Courier dispatch is off for the pilot, so the buyer is never shown a handover
  // code. The shop must not be told the buyer gives the rider one.
  it.each([
    ["en", en, /code/i],
    ["bem", bem, /code/i],
    ["nya", nya, /code/i],
    ["fr", fr, /code/i],
    ["zh", zh, /验证码/],
  ])("does not promise a handover code (%s)", (_locale, messages, pattern) => {
    expect(awaitDeliveryBody(messages)).not.toMatch(pattern);
  });

  it.each([
    ["en", en],
    ["bem", bem],
    ["nya", nya],
    ["fr", fr],
    ["zh", zh],
  ])("waiting for a rider is not the on-the-way step (%s)", (_locale, messages) => {
    const copy = waitingForRiderCopy(messages);
    const root = messages as {
      orders: { guide: { steps: { awaitDelivery: { title: string } } } };
      queue: { nextStep: { awaitDelivery: string } };
    };
    expect(copy.title).not.toBe(root.orders.guide.steps.awaitDelivery.title);
    expect(copy.hint).not.toBe(root.queue.nextStep.awaitDelivery);
    expect(`${copy.title} ${copy.body} ${copy.hint}`.toLowerCase()).not.toMatch(
      /no rider has accepted|aucun livreur ne l'a encore accepté|还没有骑手接单/,
    );
    expect(copy.body.length).toBeGreaterThan(0);
  });
});
