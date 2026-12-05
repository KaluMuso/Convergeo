export type PilotVerticalKind = "services" | "events";

/**
 * Pilot storefront: services and events are visible but not bookable yet.
 * Replace with API/feature-flag names from the booking thread when that lands.
 */
export function isComingSoon(kind: PilotVerticalKind): boolean {
  const off =
    kind === "services"
      ? process.env.NEXT_PUBLIC_PILOT_SERVICES_COMING_SOON
      : process.env.NEXT_PUBLIC_PILOT_EVENTS_COMING_SOON;
  if (off === "false" || off === "0") {
    return false;
  }
  return true;
}
