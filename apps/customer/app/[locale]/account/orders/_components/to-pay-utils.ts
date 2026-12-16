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

export type PayWithinParts =
  | { kind: "expired" }
  | { kind: "minutes"; minutes: number }
  | { kind: "hours"; hours: number; minutes: number }
  | { kind: "days"; days: number; hours: number; minutes: number };

export function computePayWithinParts(payBy: string, nowMs = Date.now()): PayWithinParts {
  const endsAt = new Date(payBy).getTime();
  if (!Number.isFinite(endsAt)) {
    return { kind: "expired" };
  }
  const ms = endsAt - nowMs;
  if (ms <= 0) {
    return { kind: "expired" };
  }
  const totalMinutes = Math.ceil(ms / 60_000);
  if (totalMinutes < 60) {
    return { kind: "minutes", minutes: totalMinutes };
  }
  const totalHours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  if (totalHours >= 24) {
    const days = Math.floor(totalHours / 24);
    const hours = totalHours % 24;
    return { kind: "days", days, hours, minutes };
  }
  return { kind: "hours", hours: totalHours, minutes };
}

export type PayWithinLabelTemplates = {
  withinMinutes: string;
  withinHoursOnly: string;
  withinHoursMinutes: string;
  withinDaysHoursMinutes: string;
  expired: string;
};

export function formatPayWithinTime(parts: PayWithinParts): string {
  switch (parts.kind) {
    case "expired":
      return "";
    case "minutes":
      return `${parts.minutes}m`;
    case "hours":
      return parts.minutes === 0 ? `${parts.hours}h` : `${parts.hours}h ${parts.minutes}m`;
    case "days":
      if (parts.hours === 0 && parts.minutes === 0) {
        return `${parts.days}d`;
      }
      return `${parts.days}d ${parts.hours}h ${parts.minutes}m`;
  }
}

export function formatPayWithinLabel(
  parts: PayWithinParts,
  templates: PayWithinLabelTemplates,
): string {
  switch (parts.kind) {
    case "expired":
      return templates.expired;
    case "minutes":
      return templates.withinMinutes.replace("{minutes}", String(parts.minutes));
    case "hours":
      if (parts.minutes === 0) {
        return templates.withinHoursOnly.replace("{hours}", String(parts.hours));
      }
      return templates.withinHoursMinutes
        .replace("{hours}", String(parts.hours))
        .replace("{minutes}", String(parts.minutes));
    case "days": {
      if (parts.hours === 0 && parts.minutes === 0) {
        return templates.withinHoursOnly.replace("{hours}", String(parts.days * 24));
      }
      return templates.withinDaysHoursMinutes
        .replace("{days}", String(parts.days))
        .replace("{hours}", String(parts.hours))
        .replace("{minutes}", String(parts.minutes));
    }
  }
}

export function totalAwaitingOrders(groups: CheckoutGroup[]): number {
  return groups.reduce((sum, group) => sum + groupAwaitingCount(group), 0);
}
