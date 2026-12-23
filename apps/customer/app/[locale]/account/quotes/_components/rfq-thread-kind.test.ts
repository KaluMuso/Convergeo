import { describe, expect, it } from "vitest";

import { isCustomerRfqThread, isListingRfqThread, isServiceRfqThread } from "./rfq-thread-kind";

import type { RfqThread } from "../../../../../lib/rfq-api";

const base: RfqThread = {
  id: "t1",
  customer_id: "c1",
  vendor_id: "v1",
  listing_id: null,
  service_id: null,
  requested_details: "x",
  status: "pending",
  quote_price_ngwee: null,
  quote_valid_until: null,
  quoted_at: null,
  last_message_at: null,
  created_at: "2026-01-01T00:00:00Z",
};

describe("rfq-thread-kind", () => {
  it("classifies listing vs service threads", () => {
    expect(isListingRfqThread({ ...base, listing_id: "l1" })).toBe(true);
    expect(isServiceRfqThread({ ...base, service_id: "s1" })).toBe(true);
    expect(isCustomerRfqThread({ ...base, listing_id: "l1" })).toBe(true);
    expect(isCustomerRfqThread({ ...base, service_id: "s1" })).toBe(true);
    expect(isCustomerRfqThread(base)).toBe(false);
  });
});
