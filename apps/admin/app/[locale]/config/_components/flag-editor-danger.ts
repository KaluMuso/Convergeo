/** Flags that move money, checkout eligibility, or whole verticals — need a danger confirm. */
export function isDangerousFeatureFlag(flag: string): boolean {
  return flag.startsWith("payout") || flag.startsWith("checkout") || flag.startsWith("vertical_");
}
