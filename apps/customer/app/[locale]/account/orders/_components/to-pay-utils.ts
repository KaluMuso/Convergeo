import type { CheckoutGroup } from "./orders-api";

export function groupAwaitingCount(group: CheckoutGroup): number {
  if (typeof group.awaiting_payment_count === "number") {
    return group.awaiting_payment_count;
  }
  return group.orders.filter((order) => order.awaiting_payment).length;
}

export function groupAwaitingTotalNgwee(group: CheckoutGroup): number {
  if (typeof group.awaiting_payment_total_ngwee === "number") {
    return group.awaiting_payment_total_ngwee;
  }
  return group.orders
    .filter((order) => order.awaiting_payment)
    .reduce((sum, order) => sum + order.total_ngwee, 0);
}

export function groupPayBy(group: CheckoutGroup): string | null {
  if (group.pay_by) {
    return group.pay_by;
  }
  const deadlines = group.orders
    .filter((order) => order.awaiting_payment && order.pay_by)
    .map((order) => order.pay_by as string);
  if (deadlines.length === 0) {
    return null;
  }
  deadlines.sort();
  return deadlines[0] ?? null;
}

export function filterAwaitingGroups(groups: CheckoutGroup[]): CheckoutGroup[] {
  return groups.filter((group) => groupAwaitingCount(group) > 0);
}

export function totalAwaitingGroups(groups: CheckoutGroup[]): number {
  return filterAwaitingGroups(groups).length;
}

export function isPayByExpired(payBy: string | null | undefined, nowMs = Date.now()): boolean {
  if (!payBy) {
    return false;
  }
  const endsAt = new Date(payBy).getTime();
  return Number.isFinite(endsAt) && endsAt <= nowMs;
}
