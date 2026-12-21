/** Delivery `ready` means the parcel is waiting for a rider. Pickup `ready` is for the buyer. */
export function readyStageCopy<T>(fulfilment: string, pickup: T, waitingForRider: T): T {
  return fulfilment === "delivery" ? waitingForRider : pickup;
}

/** List/status key. Only a delivery order at `ready` uses the rider wording. */
export function buyerStatusKey(fulfilment: string, status: string): string {
  if (fulfilment === "delivery" && status === "ready") {
    return "readyForRider";
  }
  return status;
}
