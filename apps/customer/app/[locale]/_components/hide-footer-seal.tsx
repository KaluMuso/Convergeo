/**
 * Cash orders: nobody holds the money, so the footer's "Held by Convergeo" seal is hidden
 * while a cash order is on screen. Render it only for cash orders.
 */
export function HideFooterSeal() {
  return <style data-testid="hide-footer-seal">{".v-footer__seal{display:none}"}</style>;
}
