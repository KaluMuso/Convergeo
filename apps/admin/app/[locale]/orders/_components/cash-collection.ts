import type { OrderDetail } from "./api";
import type { Board, Dispatch } from "./dispatch-board-model";

/** Ledger kinds that mean the cash for this order is already booked. */
export const CASH_BOOKED_KINDS: readonly string[] = [
  "cod_collected",
  "cod_collected_by_vendor",
  "door_payment_collected",
];

/** The API accepts a cash confirmation once the order is delivered or completed. */
const BOOKABLE_STATUSES: readonly string[] = ["delivered", "completed"];

/**
 * Door-payment states where the customer chose or tried mobile money at the door. The
 * server would book such an order as rider cash while the payment is unsettled, so the
 * button stays hidden until ops resolve the door payment on the dispatch board.
 */
const DOOR_MOBILE_MONEY_STATES: readonly string[] = ["arrived", "pending", "paid", "exception"];

/** The outbound delivery dispatch for this order (a return trip never carries cash). */
export function deliveryDispatch(order: OrderDetail, board: Board | null): Dispatch | null {
  const mine = (board?.dispatches ?? []).filter(
    (d) => d.order_id === order.id && d.direction !== "return",
  );
  const open = mine.find((d) => !["failed", "cancelled"].includes(d.status));
  return open ?? mine[mine.length - 1] ?? null;
}

/** A delivered cash order whose cash has no ledger entry and no mobile-money door payment. */
export function needsCashBooking(order: OrderDetail, dispatch: Dispatch | null = null): boolean {
  if (!order.cod) return false;
  if (!BOOKABLE_STATUSES.includes(order.status)) return false;
  if (order.ledger.some((txn) => CASH_BOOKED_KINDS.includes(txn.kind))) return false;
  const door = dispatch?.door_payment_state ?? null;
  return door === null || !DOOR_MOBILE_MONEY_STATES.includes(door);
}

/**
 * Whether to offer "Confirm cash collected". Without the dispatch board the door-payment
 * state is unknown, so the button is hidden rather than offered on a guess (the server
 * refuses an unresolved door payment too).
 */
export function canOfferCashBooking(order: OrderDetail, board: Board | null): boolean {
  if (board === null) return false;
  return needsCashBooking(order, deliveryDispatch(order, board));
}

/** The cash is booked but not everything a booking needs is there (a crash part-way). */
export function needsCashFinish(order: OrderDetail): boolean {
  if (!order.cod || !BOOKABLE_STATUSES.includes(order.status)) return false;
  return order.cod_booking?.state === "incomplete";
}

/** Cash expected, for display only: the server books its own amount from the order. */
export function cashAmountNgwee(order: OrderDetail, dispatch: Dispatch | null): number {
  if (dispatch) return dispatch.cod_amount_ngwee;
  const items = order.items.reduce((sum, item) => sum + item.unit_price_ngwee * item.qty, 0);
  return items + order.delivery_fee_ngwee;
}
