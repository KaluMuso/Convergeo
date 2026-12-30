/** Plain-language return status for staff boards (never raw DB codes). */
export function returnStatusLabel(
  status: string,
  lane: number,
  t: (key: string) => string,
): string {
  if (status === "requested") {
    if (lane === 1) {
      return t("statusRequested");
    }
    // Lane 2 is refunded at once (no shop answer); "requested" means the payout is in flight.
    if (lane === 2) {
      return t("statusRequestedChangeOfMind");
    }
    return t("statusUnknown");
  }

  switch (status) {
    case "approved":
      return t("statusApproved");
    case "awaiting_hand_refund":
      return t("statusAwaitingRefund");
    case "completed":
      return t("statusCompleted");
    case "rejected":
      return t("statusRejected");
    default:
      return t("statusUnknown");
  }
}
