import { formatK } from "@vergeo/i18n";

/**
 * Client-side pilot per-checkout cap (integer ngwee). The API enforces the same
 * limit at place-order; this mirrors it for early UX. Missing or non-positive cap
 * means no client block.
 */
export function pilotOrderLimitMessage(template: string, capNgwee: number): string {
  return template.replace("{limit}", formatK(capNgwee));
}

export function isOverPilotOrderCap(
  totalNgwee: number,
  pilotMaxOrderNgwee: number | null | undefined,
): boolean {
  if (
    typeof pilotMaxOrderNgwee !== "number" ||
    !Number.isSafeInteger(pilotMaxOrderNgwee) ||
    pilotMaxOrderNgwee <= 0
  ) {
    return false;
  }
  return totalNgwee > pilotMaxOrderNgwee;
}

export function checkoutTotalNgwee(parts: {
  subtotalNgwee: number;
  deliveryFeeNgwee?: number;
  platformFeeNgwee?: number;
  discountNgwee?: number;
}): number {
  const delivery = parts.deliveryFeeNgwee ?? 0;
  const platform = parts.platformFeeNgwee ?? 0;
  const discount = parts.discountNgwee ?? 0;
  return parts.subtotalNgwee + delivery + platform - discount;
}
