/** Mobile bottom nav height + safe area — keep in sync with VendorShell main padding. */
export const VENDOR_MOBILE_BOTTOM_NAV_OFFSET = "calc(3.5rem + env(safe-area-inset-bottom, 0px))";

/** Sticky in-page action bars (long forms) sit just above the bottom nav. */
export const VENDOR_STICKY_ACTIONS_OFFSET = `calc(${VENDOR_MOBILE_BOTTOM_NAV_OFFSET} + 0.5rem)`;

/** Reserve scroll space so home module CTAs stay above the sticky order dock on mobile. */
export const VENDOR_HOME_ORDER_DOCK_CLEARANCE = "7.75rem";

export const VENDOR_MAIN_CONTENT_ID = "vendor-main-content";
