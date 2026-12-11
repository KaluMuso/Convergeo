import { describe, expect, it } from "vitest";

import {
  primaryAction,
  type CommerceVertical,
  type PrimaryAction,
  type VerticalBuyerContext,
  type VerticalExperienceFlags,
} from "./primary-action";

type Case = {
  name: string;
  vertical: CommerceVertical;
  archetype: string;
  flags: VerticalExperienceFlags;
  buyer: VerticalBuyerContext;
  options?: { moq?: number };
  expected: Pick<PrimaryAction, "kind" | "labelKey" | "disabled" | "hintKey">;
};

const enabled: VerticalExperienceFlags = { verticalExperiencesV1: true };
const disabledFlag: VerticalExperienceFlags = { verticalExperiencesV1: false };
const retailBuyer: VerticalBuyerContext = { verifiedBuyer: false, quantity: 1 };
const verifiedBuyer = (quantity: number): VerticalBuyerContext => ({
  verifiedBuyer: true,
  quantity,
});

const CASES: Case[] = [
  {
    name: "flag off → coming soon (disabled)",
    vertical: "products",
    archetype: "buy_now",
    flags: disabledFlag,
    buyer: retailBuyer,
    expected: {
      kind: "coming_soon",
      labelKey: "primaryAction.comingSoon",
      disabled: true,
    },
  },
  {
    name: "supplies + unverified buyer → fail closed (D36 route 404; no bulk CTA)",
    vertical: "supplies",
    archetype: "wholesale_tier",
    flags: enabled,
    buyer: retailBuyer,
    expected: {
      kind: "coming_soon",
      labelKey: "primaryAction.comingSoon",
      disabled: true,
    },
  },
  {
    name: "supplies + verified buyer below MOQ → add to cart disabled",
    vertical: "supplies",
    archetype: "wholesale_tier",
    flags: enabled,
    buyer: verifiedBuyer(4),
    options: { moq: 10 },
    expected: {
      kind: "add_to_cart",
      labelKey: "primaryAction.addToCart",
      disabled: true,
      hintKey: "primaryAction.moqNotMet",
    },
  },
  {
    name: "unknown archetype → request a quote",
    vertical: "services",
    archetype: "not-a-real-archetype",
    flags: enabled,
    buyer: retailBuyer,
    expected: {
      kind: "request_quote",
      labelKey: "primaryAction.requestQuote",
      disabled: false,
    },
  },
  {
    name: "products buy_now → add to cart",
    vertical: "products",
    archetype: "buy_now",
    flags: enabled,
    buyer: retailBuyer,
    expected: {
      kind: "add_to_cart",
      labelKey: "primaryAction.addToCart",
      disabled: false,
    },
  },
  {
    name: "events event_ticket → buy tickets",
    vertical: "events",
    archetype: "event_ticket",
    flags: enabled,
    buyer: retailBuyer,
    expected: {
      kind: "buy_tickets",
      labelKey: "primaryAction.buyTickets",
      disabled: false,
    },
  },
];

describe("primaryAction", () => {
  it.each(CASES)("$name", ({ vertical, archetype, flags, buyer, options, expected }) => {
    expect(primaryAction(vertical, archetype, flags, buyer, options)).toMatchObject(expected);
  });
});
