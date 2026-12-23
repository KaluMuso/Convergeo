import { isPastEventInstance } from "./instance-time";

type InstanceForCta = {
  starts_at: string;
  ends_at?: string | null;
};

/** Mobile sticky bar only when a ticket picker is actually on the page. */
export function shouldShowEventStickyTicketCta(
  ticketTypeCount: number,
  isSoldOut: boolean,
  instances: InstanceForCta[],
): boolean {
  if (ticketTypeCount === 0 || isSoldOut) {
    return false;
  }
  return instances.some((instance) => !isPastEventInstance(instance));
}
