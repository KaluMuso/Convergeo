import { describe, expect, it } from "vitest";

import { serviceWays } from "./service-booking-mode";

const all = {
  servicesLive: true,
  servicesBookNow: true,
  servicesFreeRequests: true,
  servicesDirectQuotes: true,
};
const jobsOnly = {
  servicesLive: true,
  servicesBookNow: false,
  servicesFreeRequests: false,
  servicesDirectQuotes: false,
};
const fixed = {
  is_free: false,
  bookable: true,
  booking_price_ngwee: 40000,
  from_price_ngwee: 40000,
};
const free = { ...fixed, is_free: true, bookable: false, booking_price_ngwee: null };
const priced = { ...fixed, bookable: false, booking_price_ngwee: null, from_price_ngwee: null };

describe("serviceWays", () => {
  it.each([fixed, free, priced])(
    "offers only a posted job when just services are on",
    (service) => {
      expect(serviceWays(service, jobsOnly)).toEqual({
        bookNow: false,
        freeRequest: false,
        directQuote: false,
        postJob: true,
      });
    },
  );

  it("offers nothing while services are off, whatever the other switches say", () => {
    for (const service of [fixed, free, priced]) {
      const ways = serviceWays(service, { ...all, servicesLive: false });
      expect(Object.values(ways)).not.toContain(true);
    }
  });

  it("opens each way with its own switch", () => {
    expect(serviceWays(fixed, { ...jobsOnly, servicesBookNow: true }).bookNow).toBe(true);
    expect(serviceWays(free, { ...jobsOnly, servicesFreeRequests: true }).freeRequest).toBe(true);
    expect(serviceWays(priced, { ...jobsOnly, servicesDirectQuotes: true }).directQuote).toBe(true);
  });
});
