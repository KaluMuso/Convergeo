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
