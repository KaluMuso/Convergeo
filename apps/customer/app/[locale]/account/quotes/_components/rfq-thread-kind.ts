import type { RfqThread } from "../../../../../lib/rfq-api";

export function isListingRfqThread(thread: RfqThread): boolean {
  return thread.listing_id !== null && thread.listing_id !== undefined;
}

export function isServiceRfqThread(thread: RfqThread): boolean {
  return thread.service_id !== null && thread.service_id !== undefined;
}

export function isCustomerRfqThread(thread: RfqThread): boolean {
  return isListingRfqThread(thread) || isServiceRfqThread(thread);
}
