/** Buyer-facing return states the UI has copy for. Unknown statuses show no line. */
export type ReturnStatusKey = "waiting" | "accepted" | "refunded" | "notAccepted";

export function returnStatusKey(status: string | null | undefined): ReturnStatusKey | null {
  switch (status) {
    case "requested":
      return "waiting";
    case "awaiting_hand_refund":
      return "accepted";
    case "completed":
      return "refunded";
    case "rejected":
      return "notAccepted";
    default:
      return null;
  }
}

/**
 * The status to show for one item. A buyer who retries after a rejection has several returns on
 * the item and the list has no guaranteed order, so a live or finished return wins over a
 * rejected attempt; when every attempt was rejected the status is "rejected" whichever is read.
 */
export function existingReturnStatus(
  returns: ReadonlyArray<{ order_item_id: string; status: string }>,
  orderItemId: string,
): string | null {
  const forItem = returns.filter((r) => r.order_item_id === orderItemId);
  const live = forItem.find((r) => r.status !== "rejected");
  return (live ?? forItem[0])?.status ?? null;
}
