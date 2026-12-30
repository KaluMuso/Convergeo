/** Plain-language return status for staff boards (never raw DB codes). */
export function returnStatusLabel(status: string, t: (key: string) => string): string {
  switch (status) {
    case "requested":
      return t("statusRequested");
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
