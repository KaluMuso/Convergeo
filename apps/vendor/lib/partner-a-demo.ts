/**
 * Partner A delivery-partner demo (screens only). Switched off by default.
 *
 * Enable on staging via `NEXT_PUBLIC_PARTNER_A_DEMO_ENABLED=true` at build time —
 * no database `feature_flags` row (demo-only).
 */
export function isPartnerADemoEnabled(
  raw: string | undefined = process.env.NEXT_PUBLIC_PARTNER_A_DEMO_ENABLED,
): boolean {
  const value = raw?.trim().toLowerCase();
  return value === "true" || value === "1";
}
