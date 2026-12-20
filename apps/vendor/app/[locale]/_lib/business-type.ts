/**
 * Vendor "business type": the six-way grouping the vendor app uses to shape the
 * dashboard, navigation and empty states (flag `vendor_business_types`, default OFF).
 *
 * It is derived from `vendors.business_archetype` (chosen at onboarding), so no second
 * column is needed. The older archetypes fold into the new types:
 *   market_trader, registered_retailer   -> shop
 *   manufacturer, importer_wholesaler    -> wholesaler
 *   service_professional                 -> service_provider
 *   event_organiser                      -> event_organiser
 *   transporter                          -> transporter
 *   institution                          -> institution
 */
export const BUSINESS_TYPES = [
  "shop",
  "wholesaler",
  "service_provider",
  "event_organiser",
  "transporter",
  "institution",
] as const;

export type BusinessType = (typeof BUSINESS_TYPES)[number];

/** Feature flag (table `feature_flags`). A missing row means OFF. */
export const BUSINESS_TYPES_FLAG = "vendor_business_types";

const ARCHETYPE_TO_TYPE: Record<string, BusinessType> = {
  market_trader: "shop",
  registered_retailer: "shop",
  manufacturer: "wholesaler",
  importer_wholesaler: "wholesaler",
  service_professional: "service_provider",
  event_organiser: "event_organiser",
  transporter: "transporter",
  institution: "institution",
};

/** Map a stored `business_archetype` to a business type; unknown or empty gives null. */
export function businessTypeFromArchetype(
  archetype: string | null | undefined,
): BusinessType | null {
  if (!archetype) {
    return null;
  }
  return Object.hasOwn(ARCHETYPE_TO_TYPE, archetype) ? ARCHETYPE_TO_TYPE[archetype]! : null;
}

/** What the home screen's "Quick start" card links to, per type (path after the locale). */
export const BUSINESS_TYPE_HOME_LINK: Record<BusinessType, string> = {
  shop: "/listings",
  wholesaler: "/listings",
  service_provider: "/services",
  event_organiser: "/events",
  transporter: "/jobs",
  institution: "/profile",
};

/**
 * Empty-state copy variant for "Needs your action" per type. Types that sell products
 * share the orders wording; the others talk about their own work (jobs, bookings,
 * enquiries) so a quiet day never reads as a broken page.
 */
export type NeedsActionEmptyVariant = "orders" | "requests" | "tickets" | "jobs" | "enquiries";

export const BUSINESS_TYPE_EMPTY_VARIANT: Record<BusinessType, NeedsActionEmptyVariant> = {
  shop: "orders",
  wholesaler: "orders",
  service_provider: "requests",
  event_organiser: "tickets",
  transporter: "jobs",
  institution: "enquiries",
};

/**
 * Navigation priority: keys listed here move to the front of their group, in order.
 * Everything else keeps its default order, and nothing is added or removed (capability
 * flags still decide what is visible), so a vendor can never lose a screen.
 */
export type NavPriority = Partial<Record<"operate" | "sell" | "business", string[]>>;

export const BUSINESS_TYPE_NAV_PRIORITY: Record<BusinessType, NavPriority> = {
  shop: { operate: ["home", "orders", "listings", "returns"] },
  wholesaler: {
    operate: ["home", "orders", "listings", "source"],
    sell: ["offers", "analytics"],
  },
  service_provider: { operate: ["home"], sell: ["services", "rfq", "jobs"] },
  event_organiser: { operate: ["home"], sell: ["events", "analytics"] },
  transporter: { operate: ["home"], sell: ["jobs"] },
  institution: {
    operate: ["home"],
    sell: ["questions", "reviews"],
    business: ["profile"],
  },
};
