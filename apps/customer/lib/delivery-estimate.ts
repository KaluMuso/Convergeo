/**
 * Delivery / pickup estimate from listing lead time, computed on the Lusaka
 * clock (Africa/Lusaka, UTC+2, no DST). Output is relative ("tomorrow",
 * "in 2–3 days") so it never renders a hardcoded calendar date.
 *
 * Rules (checkout promise, King 25 Dec 2026: "next working day is the correct promise"):
 *  - stocked delivery arrives the next working day (the checkout promise, never today);
 *    stocked pickup is ready the same day when ordered before the 14:00 cut-off;
 *  - made-to-order adds `lead_time_days` (range max = lead + 1);
 *  - pickup is ready on dispatch day (made-to-order: after lead time);
 *  - nothing is dispatched on a Sunday, a Zambian public holiday or a day the shop is
 *    closed (`openDays`), so the first dispatch day skips those (24 Dec 2026).
 */
import { shopConfirmsDay } from "./shop-open-days";
import { isPublicHoliday } from "./zambia-holidays";

export type DeliveryEstimateInput = {
  deliveryAvailable: boolean;
  pickupAvailable: boolean;
  fulfilmentMode?: string | null;
  leadTimeDays?: number | null;
  inStock: boolean;
  /**
   * Weekdays ("mon".."sun") the shop is open, from its published hours. Missing or empty
   * means the hours are unknown, which is treated as open Monday to Saturday.
   */
  openDays?: readonly string[] | null;
};

export type DeliveryEstimate =
  | { kind: "delivery" | "pickup"; when: "today" | "tomorrow" }
  | { kind: "delivery" | "pickup"; when: "days"; min: number; max: number };

export type DeliveryEstimateLabels = {
  deliveryToday: string;
  deliveryTomorrow: string;
  /** ICU-free template with {min} and {max}. */
  deliveryDays: string;
  pickupToday: string;
  pickupTomorrow: string;
  pickupDays: string;
};

export const LUSAKA_CUTOFF_HOUR = 14;

/** Current hour (0–23) in Africa/Lusaka. */
// Intl.DateTimeFormat construction with a timeZone is expensive (ICU lookup); every listing
// card calls these on hydration, so build each formatter once and reuse it.
// Africa/Lusaka is a fixed UTC+2 zone (CAT, no DST), so the Lusaka wall clock is plain
// arithmetic on the UTC fields. Constructing Intl.DateTimeFormat with a timeZone costs
// ~10-15 ms of ICU setup on first use, which landed in the hydration window on every
// page that renders a listing card.
const LUSAKA_OFFSET_MS = 2 * 60 * 60 * 1000;
function lusakaClock(now: Date): Date {
  return new Date(now.getTime() + LUSAKA_OFFSET_MS);
}
const estimateDateFormats = new Map<string, Intl.DateTimeFormat>();

export function lusakaHour(now: Date): number {
  return lusakaClock(now).getUTCHours();
}

const DAY_KEYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"] as const;

/** Null or undefined hours are unknown and set no limit; a list limits the open days. */
function isOpenDay(weekday: number, openDays?: readonly string[] | null): boolean {
  return !openDays || openDays.includes(DAY_KEYS[weekday] ?? "");
}

/** Can the shop dispatch on this Lusaka calendar day? Never on a Sunday or a public holiday. */
export function isDispatchDay(
  isoDate: string,
  weekday: number,
  openDays?: readonly string[] | null,
): boolean {
  if (weekday === 0 || isPublicHoliday(isoDate)) return false;
  return isOpenDay(weekday, openDays);
}

/** Days from today to the first dispatch day: today before the cut-off, else the next one. */
export function daysToFirstDispatch(now: Date, openDays?: readonly string[] | null): number | null {
  if (shopConfirmsDay(openDays)) return null; // no day to promise: the shop confirms it
  const { date: today, weekday, minutes } = lusakaParts(now);
  if (minutes < LUSAKA_CUTOFF_HOUR * 60 && isDispatchDay(today, weekday, openDays)) return 0;
  for (let offset = 1; offset <= 60; offset += 1) {
    const day = addDays(today, offset);
    if (isDispatchDay(day, (weekday + offset) % 7, openDays)) return offset;
  }
  return null; // the shop publishes no day it can dispatch: promise nothing
}

/**
 * Push `offset` days out to the next day the shop works: no Sunday, holiday or closed day.
 * Null when the hours leave no such day (the shop confirms it).
 */
export function workingDayOffset(
  now: Date,
  offset: number,
  openDays?: readonly string[] | null,
): number | null {
  if (shopConfirmsDay(openDays)) return null;
  const { date: today, weekday } = lusakaParts(now);
  let result = offset;
  // A shop open one day a week can lose it to a holiday for weeks in a row.
  for (let guard = 0; guard < 60; guard += 1) {
    const day = addDays(today, result);
    if (isDispatchDay(day, (weekday + result) % 7, openDays)) return result;
    result += 1;
  }
  return null;
}

const SHOP_WEEK = ["mon", "tue", "wed", "thu", "fri"] as const;

/**
 * Days until a stocked delivery to a work address arrives: the next working day with no
 * Saturday (checkout never delivers to offices on a Saturday). Null when the hours leave no
 * such day, which checkout does not promise either.
 */
function workAddressOffset(now: Date, openDays?: readonly string[] | null): number | null {
  const weekdays = (openDays ?? SHOP_WEEK).filter((day) => day !== "sat");
  if (shopConfirmsDay(weekdays)) return null;
  return workingDayOffset(now, 1, weekdays);
}

export function estimateDelivery(
  input: DeliveryEstimateInput,
  now: Date = new Date(),
): DeliveryEstimate | null {
  if (!input.inStock || (!input.deliveryAvailable && !input.pickupAvailable)) {
    return null;
  }
  const madeToOrder = input.fulfilmentMode === "made_to_order";
  const lead = madeToOrder ? Math.max(1, input.leadTimeDays ?? 1) : 0;
  const firstDispatch = daysToFirstDispatch(now, input.openDays);
  if (firstDispatch === null) return null;
  const kind = input.deliveryAvailable ? "delivery" : "pickup";
  // Stocked delivery arrives the next working day, the same promise checkout shows (never
  // today). Pickup is ready on the dispatch day, and made-to-order adds its lead time.
  const dispatchOffset = kind === "delivery" && !madeToOrder ? 1 : firstDispatch + lead;
  const first = workingDayOffset(now, dispatchOffset, input.openDays);
  if (first === null) return null;
  const last = workingDayOffset(now, first + 1, input.openDays);
  if (last === null) return null;
  if (madeToOrder) {
    return {
      kind,
      when: "days",
      min: first,
      max: last,
    };
  }
  if (kind === "delivery") {
    // The page does not know the address type. Work addresses get no Saturday delivery, so on
    // a Friday a home buyer is promised Saturday and an office Monday: show both ends rather
    // than "tomorrow", which checkout would then contradict for an office.
    const work = workAddressOffset(now, input.openDays);
    if (work !== null && work > first) return { kind, when: "days", min: first, max: work };
  }
  if (first === 0) return { kind, when: "today" };
  if (first === 1) return { kind, when: "tomorrow" };
  return { kind, when: "days", min: first, max: last };
}

export function formatDeliveryEstimate(
  estimate: DeliveryEstimate | null,
  labels: DeliveryEstimateLabels,
): string | null {
  if (!estimate) return null;
  const isDelivery = estimate.kind === "delivery";
  if (estimate.when === "days") {
    return (isDelivery ? labels.deliveryDays : labels.pickupDays)
      .replace("{min}", String(estimate.min))
      .replace("{max}", String(estimate.max));
  }
  if (estimate.when === "today") return isDelivery ? labels.deliveryToday : labels.pickupToday;
  return isDelivery ? labels.deliveryTomorrow : labels.pickupTomorrow;
}

const MS_PER_DAY = 86_400_000;

export type ReadyDateInput = {
  kind: "delivery" | "pickup";
  /** Made-to-order lead time in days. */
  leadTimeDays: number;
  /** Shop open weekdays; see `DeliveryEstimateInput.openDays`. */
  openDays?: readonly string[] | null;
};

/**
 * Estimated calendar date a made-to-order item is ready (pickup) or arrives
 * (delivery), on the Lusaka clock: after the 14:00 cut-off production starts the
 * next day, then `leadTimeDays`, then one more day for delivery. Africa/Lusaka has
 * no DST, so adding whole days to the instant keeps the Lusaka calendar correct.
 */
export function estimateReadyDate(input: ReadyDateInput, now: Date = new Date()): Date | null {
  const lead = Math.max(1, Math.round(input.leadTimeDays));
  const firstDispatch = daysToFirstDispatch(now, input.openDays);
  if (firstDispatch === null) return null; // no day to promise: the shop confirms it
  const offsetDays = workingDayOffset(
    now,
    firstDispatch + lead + (input.kind === "delivery" ? 1 : 0),
    input.openDays,
  );
  return offsetDays === null ? null : new Date(now.getTime() + offsetDays * MS_PER_DAY);
}

/** Intl has no bem/nya data; fall back to the Zambian English formats. */
function intlLocale(locale: string): string {
  return locale === "fr" || locale === "zh" || locale === "sw" ? locale : "en-ZM";
}

/** "Fri 28 Nov" — day + month in the viewer's language, always on the Lusaka calendar. */
export function formatEstimateDate(date: Date, locale: string): string {
  const key = intlLocale(locale);
  let format = estimateDateFormats.get(key);
  if (!format) {
    format = new Intl.DateTimeFormat(key, {
      timeZone: "Africa/Lusaka",
      weekday: "short",
      day: "numeric",
      month: "short",
    });
    estimateDateFormats.set(key, format);
  }
  return format.format(date);
}

export type AddressType = "home" | "work";

export type DeliveryPromise = {
  day: "today" | "tomorrow" | "later";
  /** ISO date (YYYY-MM-DD) on the Lusaka calendar. */
  date: string;
  /** "HH:MM" on the Lusaka clock. */
  windowStart: string;
  windowEnd: string;
};

type LusakaParts = { date: string; weekday: number; minutes: number };

function lusakaParts(now: Date): LusakaParts {
  const c = lusakaClock(now);
  const pad = (n: number) => String(n).padStart(2, "0");
  return {
    date: `${c.getUTCFullYear()}-${pad(c.getUTCMonth() + 1)}-${pad(c.getUTCDate())}`,
    weekday: c.getUTCDay(),
    minutes: c.getUTCHours() * 60 + c.getUTCMinutes(),
  };
}

function addDays(isoDate: string, days: number): string {
  const [y, m, d] = isoDate.split("-").map((value) => Number.parseInt(value, 10));
  const next = new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, (d ?? 1) + days));
  return next.toISOString().slice(0, 10);
}

const hhmm = (minutes: number) =>
  `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;

const ROUND1: [number, number] = [12 * 60, 14 * 60 + 30];
const SATURDAY: [number, number] = [11 * 60, 14 * 60];
const WORK_LATEST = 16 * 60 + 45;

/**
 * Promised delivery day and window, mirroring the API's `shop_delivery_promise`
 * (services/api/app/services/logistics/area_pricing.py). The API's answer (fulfilment
 * step `delivery_promise`) wins once it is known; this is the before-submit preview.
 * Most orders arrive the next working day, so today is never promised: the day skips
 * Sundays, public holidays and days the shop is closed (`openDays`).
 * Window: 12:00-14:30 (work addresses never later than 16:45); Saturday homes only,
 * 11:00-14:00. Null when the hours leave no day to deliver on: the shop confirms the day.
 */
export function deliveryPromise(
  now: Date,
  addressType: AddressType = "home",
  rain = false,
  openDays?: readonly string[] | null,
): DeliveryPromise | null {
  if (shopConfirmsDay(openDays)) return null; // no day to promise: the shop confirms it
  const { date: today, weekday } = lusakaParts(now);
  const closed = (iso: string, dow: number) => isPublicHoliday(iso) || !isOpenDay(dow, openDays);
  let offset = 1;
  let day = (weekday + 1) % 7;
  while (
    day === 0 ||
    (day === 6 && addressType === "work") ||
    closed(addDays(today, offset), day)
  ) {
    offset += 1;
    day = (day + 1) % 7;
    // The hours leave no day to deliver on (for example Saturday only and a work address):
    // promise nothing, as the API does after 21 days.
    if (offset > 21) return null;
  }
  const date = addDays(today, offset);
  const window = day === 6 ? SATURDAY : ROUND1;
  let end = window[1] + (rain ? 30 : 0);
  if (addressType === "work") end = Math.min(end, WORK_LATEST);
  const gap = date === today ? 0 : date === addDays(today, 1) ? 1 : 2;
  return {
    day: gap === 0 ? "today" : gap === 1 ? "tomorrow" : "later",
    date,
    windowStart: hhmm(window[0]),
    windowEnd: hhmm(end),
  };
}
