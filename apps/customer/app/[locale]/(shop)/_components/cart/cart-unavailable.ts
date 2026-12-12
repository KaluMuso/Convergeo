import type { CartResponse, ChangeNotice } from "./mini-cart-drawer";

/** Conflict codes that mean the line cannot be checked out and should be removable. */
export const UNAVAILABLE_CART_CONFLICT_CODES = new Set([
  "cart.listing_unavailable",
  "cart.listing_inactive",
  "cart.variant_unavailable",
  "cart.variant_out_of_stock",
]);

export function isUnavailableCartConflict(code: string): boolean {
  return UNAVAILABLE_CART_CONFLICT_CODES.has(code);
}

export function collectUnavailableListingIds(input: {
  cart: CartResponse | null;
  notices: ChangeNotice[];
}): string[] {
  const ids = new Set<string>();
  for (const notice of input.notices) {
    if (notice.kind === "out_of_stock") {
      ids.add(notice.listing_id);
    }
  }
  for (const conflict of input.cart?.conflicts ?? []) {
    if (isUnavailableCartConflict(conflict.code)) {
      ids.add(conflict.listing_id);
    }
  }
  return [...ids];
}

export function parseHighlightListingIds(value: string | null): Set<string> {
  if (!value?.trim()) {
    return new Set();
  }
  return new Set(
    value
      .split(",")
      .map((part) => part.trim())
      .filter((id) => id.length > 0),
  );
}

export function buildCartUnavailableHighlightParam(listingIds: readonly string[]): string {
  const unique = [...new Set(listingIds.map((id) => id.trim()).filter(Boolean))];
  if (unique.length === 0) {
    return "";
  }
  return `highlight=${encodeURIComponent(unique.join(","))}`;
}

export function conflictListingIdsOnlyInConflicts(
  cart: CartResponse,
  unavailableIds: readonly string[],
): string[] {
  const visible = new Set(cart.items.map((item) => item.listing_id));
  return unavailableIds.filter((id) => !visible.has(id));
}
