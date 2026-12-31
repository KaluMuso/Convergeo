/**
 * Plain-language "what happens next" for a vendor order.
 *
 * Mirrors the API order state machine (services/api/app/services/orders/state.py):
 *   delivery: placed → confirmed → processing → (ready) → shipped → delivered → completed
 *   pickup:   placed → confirmed → processing → ready → delivered → completed
 * Any non-terminal status may go to cancelled. This module only decides which
 * explanation to show — the server stays the authority on available actions.
 */

export type OrderNextStepKey =
  | "awaitBuyerPayment"
  | "confirm"
  | "pack"
  | "handToRider"
  | "readyForPickup"
  | "awaitCollection"
  | "awaitRider"
  | "waitingForRider"
  | "awaitDelivery"
  | "awaitConfirmation"
  | "done"
  | "cancelled"
  | "unknown";

export type OrderGuidanceInput = {
  status: string;
  fulfilment: string;
  /** When given, lets the guide tell "shop hands over" from "courier dispatch carries it". */
  available_actions?: readonly string[];
};

/** Steps where the vendor has to do something now. */
export const VENDOR_ACTION_STEPS: ReadonlySet<OrderNextStepKey> = new Set([
  "confirm",
  "pack",
  "handToRider",
  "readyForPickup",
  "awaitRider",
]);

export function orderNextStep({
  status,
  fulfilment,
  available_actions,
}: OrderGuidanceInput): OrderNextStepKey {
  const pickup = fulfilment === "pickup";
  switch (status) {
    case "placed":
      if (available_actions !== undefined && !available_actions.includes("confirm")) {
        return "awaitBuyerPayment";
      }
      return "confirm";
    case "confirmed":
      return "pack";
    case "processing":
      return pickup ? "readyForPickup" : "handToRider";
    case "ready":
      // A delivery order in `ready` (event ready_for_collection) waits for the RIDER, not
      // for a buyer at the counter; the shop still has to hand over and mark it sent.
      if (pickup) {
        return "awaitCollection";
      }
      // Courier dispatch hides `ship`. The parcel is packed and waiting for a
      // rider to accept it. It is not on the way until the status is shipped.
      if (available_actions && !available_actions.includes("ship")) {
        return "waitingForRider";
      }
      return "awaitRider";
    case "shipped":
      return "awaitDelivery";
    case "delivered":
      return "awaitConfirmation";
    case "completed":
      return "done";
    case "cancelled":
      return "cancelled";
    default:
      return "unknown";
  }
}

export function needsVendorAction(input: OrderGuidanceInput): boolean {
  return VENDOR_ACTION_STEPS.has(orderNextStep(input));
}

/** Delivery orders still to be handed to a rider are bound by the 14:00 cut-off. */
export function isBoundByDispatchCutoff(input: OrderGuidanceInput): boolean {
  if (input.fulfilment === "pickup") {
    return false;
  }
  const step = orderNextStep(input);
  return step === "confirm" || step === "pack" || step === "handToRider" || step === "awaitRider";
}

export type TimelineStepState = "done" | "current" | "upcoming";

export type TimelineEventInput = {
  to_status: string;
  note: string | null;
  created_at: string;
};

export type OrderTimelineStep = {
  status: string;
  state: TimelineStepState;
  at: string | null;
  note: string | null;
};

const DELIVERY_PATH = ["placed", "confirmed", "processing", "shipped", "delivered", "completed"];
// Delivery orders the shop marked "ready for the rider" pass through `ready` before `shipped`.
const DELIVERY_READY_PATH = [
  "placed",
  "confirmed",
  "processing",
  "ready",
  "shipped",
  "delivered",
  "completed",
];
const PICKUP_PATH = ["placed", "confirmed", "processing", "ready", "delivered", "completed"];

export function orderStatusPath(fulfilment: string, includeReady = false): string[] {
  if (fulfilment === "pickup") {
    return PICKUP_PATH;
  }
  return includeReady ? DELIVERY_READY_PATH : DELIVERY_PATH;
}

/**
 * Full lifecycle with done / current / upcoming markers so vendors see what is
 * still ahead, not only what already happened. A cancelled order shows the
 * steps it reached and then the cancellation as the current (final) step.
 */
export function orderTimelineSteps(
  order: OrderGuidanceInput & { timeline: TimelineEventInput[] },
): OrderTimelineStep[] {
  const latestByStatus = new Map<string, TimelineEventInput>();
  for (const event of order.timeline) {
    latestByStatus.set(event.to_status, event);
  }
  const path = orderStatusPath(
    order.fulfilment,
    order.status === "ready" || latestByStatus.has("ready"),
  );

  if (order.status === "cancelled") {
    const reached = path.filter((status) => status === "placed" || latestByStatus.has(status));
    const steps: OrderTimelineStep[] = reached.map((status) => ({
      status,
      state: "done",
      at: latestByStatus.get(status)?.created_at ?? null,
      note: latestByStatus.get(status)?.note ?? null,
    }));
    const cancelEvent = latestByStatus.get("cancelled");
    steps.push({
      status: "cancelled",
      state: "current",
      at: cancelEvent?.created_at ?? null,
      note: cancelEvent?.note ?? null,
    });
    return steps;
  }

  const currentIndex = path.indexOf(order.status);
  return path.map((status, index) => {
    const event = latestByStatus.get(status);
    let state: TimelineStepState;
    if (currentIndex === -1) {
      state = event ? "done" : "upcoming";
    } else if (index < currentIndex) {
      state = "done";
    } else if (index === currentIndex) {
      state = status === "completed" ? "done" : "current";
    } else {
      state = "upcoming";
    }
    return { status, state, at: event?.created_at ?? null, note: event?.note ?? null };
  });
}

/**
 * What the rider (or the shop, at its counter) collects in cash: the items plus the delivery
 * fee. Showing the fee alone made a K180 order look like it was due K30.
 */
export function cashToCollectNgwee(order: {
  items: { unit_price_ngwee: number; qty: number }[];
  delivery_fee_ngwee: number;
}): number {
  return (
    order.items.reduce((sum, item) => sum + item.unit_price_ngwee * item.qty, 0) +
    order.delivery_fee_ngwee
  );
}
