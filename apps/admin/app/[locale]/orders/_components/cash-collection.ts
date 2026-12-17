import type { OrderDetail } from "./api";

/** Ledger kinds that mean the cash for this order is already booked. */
export const CASH_BOOKED_KINDS: readonly string[] = [
  "cod_collected",
  "cod_collected_by_vendor",
  "door_payment_collected",
];

/** The API accepts a cash confirmation once the order is delivered or completed. */
const BOOKABLE_STATUSES: readonly string[] = ["delivered", "completed"];

/** A delivered cash order whose cash has no ledger entry yet. */
export function needsCashBooking(order: OrderDetail): boolean {
  if (!order.cod) return false;
  if (!BOOKABLE_STATUSES.includes(order.status)) return false;
  return !order.ledger.some((txn) => CASH_BOOKED_KINDS.includes(txn.kind));
}
