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

export type PilotLimitTemplates = {
  /** `checkout.payment.pilotOrderLimit` ({limit}). */
  order?: string;
  /** `checkout.payment.pilotDailyLimit` ({limit}, {remaining}). */
  dailyCustomer?: string;
  /** `checkout.payment.pilotPlatformLimit` (no amounts). */
  dailyPlatform?: string;
};

/**
 * The shopper sentence for a server-side pilot limit refusal, or null when the
 * template or an amount it needs is missing (the caller keeps its fallback).
 */
export function pilotLimitRefusalMessage(
  templates: PilotLimitTemplates,
  refusal: {
    limit: "order" | "daily_customer" | "daily_platform";
    limitNgwee?: number;
    remainingNgwee?: number;
  },
): string | null {
  const { limit, limitNgwee, remainingNgwee } = refusal;
  if (limit === "daily_platform") return templates.dailyPlatform ?? null;
  if (limitNgwee === undefined) return null;
  if (limit === "order") {
    return templates.order ? pilotOrderLimitMessage(templates.order, limitNgwee) : null;
  }
  if (!templates.dailyCustomer || remainingNgwee === undefined) return null;
  return pilotOrderLimitMessage(templates.dailyCustomer, limitNgwee).replace(
    "{remaining}",
    formatK(remainingNgwee),
  );
}
