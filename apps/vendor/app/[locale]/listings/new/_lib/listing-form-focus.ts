/** Stable DOM ids for listing create/edit fields (match API error keys). */
export function listingFieldDomId(fieldKey: string): string {
  return `listing-field-${fieldKey}`;
}

/** Locates a shared listing field when the control id is on an input, not on a group wrapper. */
export const LISTING_FIELD_ANCHOR_ATTR = "data-listing-field";

/** Tab order / scroll order for shared listing field errors. */
export const LISTING_SHARED_FIELD_FOCUS_ORDER = [
  "price_ngwee",
  "product_class",
  "unit_step_milli",
  "min_steps",
  "condition",
  "condition_detail",
  "defect_notes",
  "fulfilment_mode",
  "lead_time_days",
  "vendor_capacity_per_week",
  "stock_mode",
  "stock_qty",
  "fulfilment_options",
  "moq",
] as const;

export const QUICK_LIST_FIELD_FOCUS_ORDER = [
  "title_override",
  "category_id",
  "description",
  ...LISTING_SHARED_FIELD_FOCUS_ORDER,
] as const;

export const NEW_CANONICAL_FIELD_FOCUS_ORDER = [
  "product_name",
  "category_id",
  ...LISTING_SHARED_FIELD_FOCUS_ORDER,
] as const;

export const ATTACH_FIELD_FOCUS_ORDER = [...LISTING_SHARED_FIELD_FOCUS_ORDER] as const;

const FOCUSABLE_SELECTOR = "input, select, textarea, button";

function isUsableFocusTarget(element: HTMLElement): boolean {
  if (!element.matches(FOCUSABLE_SELECTOR)) {
    return false;
  }
  return !("disabled" in element && (element as HTMLInputElement).disabled);
}

function firstUsableControl(host: HTMLElement): HTMLElement | null {
  if (isUsableFocusTarget(host)) {
    return host;
  }
  for (const candidate of host.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)) {
    if (isUsableFocusTarget(candidate)) {
      return candidate;
    }
  }
  return null;
}

function resolveListingFieldHost(fieldKey: string): HTMLElement | null {
  return (
    document.getElementById(listingFieldDomId(fieldKey)) ??
    document.querySelector<HTMLElement>(`[${LISTING_FIELD_ANCHOR_ATTR}="${fieldKey}"]`)
  );
}

/**
 * Move focus to the first invalid field in `order`, opened for assistive tech.
 * Returns the error key focused, if any.
 */
export function focusFirstListingFieldError(
  errors: Record<string, string>,
  order: readonly string[],
): string | null {
  const firstKey = order.find((key) => Boolean(errors[key]));
  if (!firstKey) {
    return null;
  }
  const host = resolveListingFieldHost(firstKey);
  if (!host) {
    return firstKey;
  }
  const control = firstUsableControl(host);
  host.scrollIntoView?.({ block: "nearest" });
  control?.focus?.({ preventScroll: true });
  return firstKey;
}

export function scheduleFocusFirstListingFieldError(
  errors: Record<string, string>,
  order: readonly string[],
): void {
  requestAnimationFrame(() => {
    focusFirstListingFieldError(errors, order);
  });
}
