const BEFORE_DISPATCH_STATUSES = ["placed", "confirmed", "processing", "ready"] as const;

export type OrderHelpBodyKey =
  "help.beforeDispatch" | "help.beforePickupCollect" | "help.afterDispatch";

/** Picks the orders namespace key for the help blurb on the order detail page. */
export function orderHelpBodyKey(status: string, fulfilment: string): OrderHelpBodyKey {
  if (!BEFORE_DISPATCH_STATUSES.includes(status as (typeof BEFORE_DISPATCH_STATUSES)[number])) {
    return "help.afterDispatch";
  }
  if (fulfilment === "pickup" && status === "ready") {
    return "help.beforePickupCollect";
  }
  return "help.beforeDispatch";
}

export type PostDeliveryActionsTitleKey = "detail.actionsTitleInTransit" | "detail.actionsTitle";

/** Section title for return/report links — truthful while the parcel is still on the way. */
export function postDeliveryActionsTitleKey(status: string): PostDeliveryActionsTitleKey {
  return status === "shipped" ? "detail.actionsTitleInTransit" : "detail.actionsTitle";
}
