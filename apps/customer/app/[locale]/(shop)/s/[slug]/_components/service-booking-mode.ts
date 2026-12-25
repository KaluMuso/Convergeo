import type { StorefrontConfig } from "../../../../../../lib/storefront-config";

/** The card on the service page that books, requests or asks for a price. */
export const SERVICE_SIDEBAR_CTA_ID = "service-sidebar-cta";

type ServiceOffer = {
  is_free?: boolean;
  bookable: boolean;
  booking_price_ngwee: number | null;
  from_price_ngwee: number | null;
};

export type ServiceWays = {
  bookNow: boolean;
  freeRequest: boolean;
  /** Ask this one provider for a price. */
  directQuote: boolean;
  /** Posting a job is always there, unless the service can simply be requested for free. */
  postJob: boolean;
};

/**
 * What a customer can do on a service page. Posting a job comes with `services_live`; booking
 * at a fixed price, free requests and asking one provider each have their own switch, off
 * until that way works from start to finish.
 */
export function serviceWays(
  service: ServiceOffer,
  config: Pick<
    StorefrontConfig,
    "servicesLive" | "servicesBookNow" | "servicesFreeRequests" | "servicesDirectQuotes"
  >,
): ServiceWays {
  const live = config.servicesLive;
  const freeRequest = live && config.servicesFreeRequests && service.is_free === true;
  const directQuote =
    live && config.servicesDirectQuotes && !service.is_free && service.from_price_ngwee === null;
  return {
    bookNow:
      live &&
      config.servicesBookNow &&
      !service.is_free &&
      service.bookable &&
      Boolean(service.booking_price_ngwee),
    freeRequest,
    directQuote,
    postJob: live && !freeRequest && !directQuote,
  };
}
