import type { FeatureFlag } from "./api";

/** Flags that move money or change checkout/refund behaviour — require confirm before toggle. */
export const MONEY_AFFECTING_FLAGS = new Set([
  "payouts_enabled",
  "coupons",
  "checkout_unverified_contact_phone",
  "refunds",
  "pay_at_door",
  "event_organiser_advance",
  "event_paid_tickets_live",
]);

export function isMoneyAffectingFlag(flag: string): boolean {
  return MONEY_AFFECTING_FLAGS.has(flag);
}

const GROUP_SPECS: { key: string; flags: readonly string[] }[] = [
  {
    key: "launch",
    flags: ["public_launch"],
  },
  {
    key: "payments",
    flags: ["payouts_enabled", "refunds", "zamtel_collections", "wallet", "pay_at_door"],
  },
  {
    key: "checkout",
    flags: [
      "coupons",
      "gift_orders",
      "birthday_greetings",
      "checkout_unverified_contact_phone",
      "abandoned_cart",
      "bundles",
      "business_offers",
    ],
  },
  {
    key: "catalog",
    flags: [
      "shared_canonical_photos",
      "product_class_c_customer_release",
      "product_class_d_customer_release",
      "product_class_d_operations_approved",
      "product_class_e_customer_release",
    ],
  },
  {
    key: "events",
    flags: [
      "events_live",
      "event_paid_tickets_live",
      "event_approval_required",
      "event_ticket_sending_live",
      "events_collaboration",
      "event_organiser_advance",
    ],
  },
  {
    key: "services",
    flags: ["services_live"],
  },
  {
    key: "vendor",
    flags: ["vendor_plans", "paid_tiers", "multi_branch", "vendor_weekly_digest"],
  },
  {
    key: "social",
    flags: ["social_contacts", "clips", "clips_comments", "waha_vendor_intake"],
  },
  {
    key: "engagement",
    flags: ["loyalty_points", "web_push"],
  },
  {
    key: "operations",
    flags: ["courier_dispatch", "analytics_v2_collect", "analytics_v2_rollups", "admin_ai_assist"],
  },
];

const FLAG_TO_GROUP = new Map<string, string>(
  GROUP_SPECS.flatMap(({ key, flags }) => flags.map((flag) => [flag, key] as const)),
);

const GROUP_ORDER = [...GROUP_SPECS.map((g) => g.key), "other"];

export function groupFlags(rows: FeatureFlag[]): { key: string; items: FeatureFlag[] }[] {
  const buckets = new Map<string, FeatureFlag[]>();
  for (const row of rows) {
    const key = FLAG_TO_GROUP.get(row.flag) ?? "other";
    const list = buckets.get(key);
    if (list) {
      list.push(row);
    } else {
      buckets.set(key, [row]);
    }
  }
  for (const list of buckets.values()) {
    list.sort((a, b) => a.flag.localeCompare(b.flag));
  }
  return GROUP_ORDER.filter((key) => buckets.has(key)).map((key) => ({
    key,
    items: buckets.get(key)!,
  }));
}
