/** Commerce verticals that share the VerticalShell detail experience (D2). */
export const COMMERCE_VERTICALS = [
  "products",
  "services",
  "events",
  "supplies",
  "directory",
] as const;

export type CommerceVertical = (typeof COMMERCE_VERTICALS)[number];

/**
 * Transaction archetypes (strategy bible six patterns + wholesale tier + directory lead).
 * Unknown string values fall back to request-quote.
 */
export const TRANSACTION_ARCHETYPES = [
  "buy_now",
  "bookable",
  "reservation",
  "walk_in",
  "quote",
  "event_ticket",
  "wholesale_tier",
  "directory_lead",
] as const;

export type TransactionArchetype = (typeof TRANSACTION_ARCHETYPES)[number];

export type VerticalExperienceFlags = {
  /**
   * Storefront flag `vertical_shell_v2` (default off).
   * Fail closed: anything other than `true` keeps the sticky CTA on disabled "Coming soon".
   */
  verticalShellV2: boolean;
};

export type VerticalBuyerContext = {
  /** Verified business buyer (supplies bulk / tier pricing). */
  verifiedBuyer: boolean;
  /** Line quantity used for MOQ checks on supplies. */
  quantity: number;
};

export type PrimaryActionKind =
  | "add_to_cart"
  | "buy_tickets"
  | "book"
  | "request_quote"
  | "request_bulk_price"
  | "contact"
  | "coming_soon";

export type PrimaryAction = {
  kind: PrimaryActionKind;
  /** Key path inside the `verticals` namespace (e.g. `primaryAction.addToCart`). */
  labelKey: string;
  disabled: boolean;
  hintKey?: string;
};

const ACTION_LABEL_KEYS: Record<PrimaryActionKind, string> = {
  add_to_cart: "primaryAction.addToCart",
  buy_tickets: "primaryAction.buyTickets",
  book: "primaryAction.book",
  request_quote: "primaryAction.requestQuote",
  request_bulk_price: "primaryAction.requestBulkPrice",
  contact: "primaryAction.contact",
  coming_soon: "primaryAction.comingSoon",
};

const ARCHETYPE_TO_KIND: Record<TransactionArchetype, PrimaryActionKind> = {
  buy_now: "add_to_cart",
  bookable: "book",
  reservation: "book",
  walk_in: "contact",
  quote: "request_quote",
  event_ticket: "buy_tickets",
  wholesale_tier: "add_to_cart",
  directory_lead: "contact",
};

function isTransactionArchetype(value: string): value is TransactionArchetype {
  return (TRANSACTION_ARCHETYPES as readonly string[]).includes(value);
}

export type PrimaryActionOptions = {
  /** Supplies minimum order quantity (integer ≥ 1). Ignored outside supplies. */
  moq?: number;
};

/**
 * Pure resolver for the sticky primary CTA on vertical detail pages.
 * Callers map `labelKey` / `hintKey` through the `verticals` i18n namespace.
 */
export function primaryAction(
  vertical: CommerceVertical,
  archetype: string,
  flags: VerticalExperienceFlags,
  buyer: VerticalBuyerContext,
  options: PrimaryActionOptions = {},
): PrimaryAction {
  if (flags.verticalShellV2 !== true) {
    return {
      kind: "coming_soon",
      labelKey: ACTION_LABEL_KEYS.coming_soon,
      disabled: true,
    };
  }

  if (vertical === "supplies") {
    // D36: non-verified buyers never reach supplies detail (404 at route). No public
    // "Request bulk price" CTA — fail closed if this resolver is called anyway.
    if (!buyer.verifiedBuyer) {
      return {
        kind: "coming_soon",
        labelKey: ACTION_LABEL_KEYS.coming_soon,
        disabled: true,
      };
    }

    const moq = options.moq ?? 1;
    if (buyer.quantity < moq) {
      return {
        kind: "add_to_cart",
        labelKey: ACTION_LABEL_KEYS.add_to_cart,
        disabled: true,
        hintKey: "primaryAction.moqNotMet",
      };
    }
  }

  if (!isTransactionArchetype(archetype)) {
    return {
      kind: "request_quote",
      labelKey: ACTION_LABEL_KEYS.request_quote,
      disabled: false,
    };
  }

  const kind = ARCHETYPE_TO_KIND[archetype];
  return {
    kind,
    labelKey: ACTION_LABEL_KEYS[kind],
    disabled: false,
  };
}
