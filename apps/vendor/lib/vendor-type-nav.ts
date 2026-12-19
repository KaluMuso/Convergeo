import type {
  VendorNavGroup,
  VendorNavItemKey,
  VendorMobilePrimaryKey,
} from "../app/[locale]/_components/vendor-nav-config";
import {
  VENDOR_MOBILE_TAB_KEYS,
  VENDOR_MORE_MENU_KEY,
  buildVendorMoreMenuGroups,
  flattenVendorNavItems,
} from "../app/[locale]/_components/vendor-nav-config";

import type { VendorBusinessType } from "./vendor-business-type";

/** Bottom-tab order per business type (capability filtering still applies). */
export const MOBILE_PRIMARY_BY_TYPE: Record<VendorBusinessType, VendorNavItemKey[]> = {
  shop: ["home", "orders", "listings"],
  wholesaler: ["home", "listings", "source"],
  service_provider: ["home", "services", "rfq"],
  event_organiser: ["home", "events", "scan"],
  transporter: ["home", "jobs", "orders"],
  institution: ["home", "listings", "profile"],
};

/** Sidebar / More-menu priority within each group (unknown keys trail in original order). */
export const NAV_ITEM_PRIORITY_BY_TYPE: Record<VendorBusinessType, VendorNavItemKey[]> = {
  shop: ["home", "orders", "listings", "returns", "scan", "source"],
  wholesaler: ["home", "source", "listings", "orders", "offers", "rfq", "analytics"],
  service_provider: ["home", "services", "rfq", "jobs", "orders", "listings", "reviews"],
  event_organiser: ["home", "events", "scan", "orders", "listings", "analytics", "payouts"],
  transporter: ["home", "jobs", "orders", "payouts", "returns", "scan"],
  institution: ["home", "listings", "profile", "orders", "settings", "extras"],
};

function sortByPriority<T extends { key: VendorNavItemKey }>(
  items: T[],
  priority: VendorNavItemKey[],
): T[] {
  const rank = new Map(priority.map((key, index) => [key, index]));
  return [...items].sort((a, b) => {
    const ra = rank.get(a.key) ?? Number.MAX_SAFE_INTEGER;
    const rb = rank.get(b.key) ?? Number.MAX_SAFE_INTEGER;
    return ra - rb;
  });
}

export function applyVendorTypeNavOrdering(
  groups: VendorNavGroup[],
  type: VendorBusinessType,
): VendorNavGroup[] {
  const priority = NAV_ITEM_PRIORITY_BY_TYPE[type];
  return groups.map((group) => ({
    ...group,
    items: sortByPriority(group.items, priority),
  }));
}

/** Same contract as `buildVendorMobilePrimary`, with type-specific tab order. */
export function buildVendorMobilePrimaryForType(
  groups: VendorNavGroup[],
  type: VendorBusinessType,
): VendorMobilePrimaryKey[] {
  const visibleKeys = new Set(flattenVendorNavItems(groups).map((item) => item.key));
  const primary: VendorMobilePrimaryKey[] = [];

  for (const key of MOBILE_PRIMARY_BY_TYPE[type]) {
    if (visibleKeys.has(key)) {
      primary.push(key);
    }
  }

  const moreItems = buildVendorMoreMenuGroups(groups).flatMap((group) => group.items);
  if (moreItems.length > 0) {
    primary.push(VENDOR_MORE_MENU_KEY);
  }

  return primary.length > 0 ? primary : [];
}

/** Keys that should appear in the mobile tab bar for this type when visible. */
export function typeMobileTabKeys(type: VendorBusinessType): Set<VendorNavItemKey> {
  return new Set(MOBILE_PRIMARY_BY_TYPE[type].filter((key) => VENDOR_MOBILE_TAB_KEYS.has(key)));
}
