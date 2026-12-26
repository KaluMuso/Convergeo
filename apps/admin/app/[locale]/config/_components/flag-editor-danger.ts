const DANGEROUS_EXACT = new Set([
  "pay_at_door",
  "services_live",
  "services_book_now",
  "services_free_requests",
  "services_direct_quotes",
  "events_live",
  "zamtel_collections",
  "paid_tiers",
  "wallet",
  "courier_dispatch",
  "event_organiser_advance",
]);

/** Flags that move money, checkout eligibility, or whole verticals — need a danger confirm. */
export function isDangerousFeatureFlag(flag: string): boolean {
  return (
    DANGEROUS_EXACT.has(flag) ||
    flag.startsWith("payout") ||
    flag.startsWith("checkout") ||
    flag.startsWith("vertical_")
  );
}
