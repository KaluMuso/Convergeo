/**
 * Cart line removal focus handling.
 *
 * Pick the target BEFORE the removal is awaited (the removed line, and possibly its
 * neighbours, are detached afterwards), then focus it once the DOM has settled. If the
 * target is gone, fall back to the empty-cart panel, then to the cart page heading, so
 * focus is never left on a detached node.
 */
export const CART_EMPTY_FOCUS_SELECTOR = "[data-cart-empty-focus]";
const CART_HEADING_SELECTOR = "[data-testid='cart-page-header'] h1, h1";

export function pickCartLineFocusTarget(removedLine: HTMLElement | null): HTMLElement | null {
  const parent = removedLine?.parentElement;
  if (!removedLine || !parent) {
    return null;
  }
  const lines = Array.from(parent.querySelectorAll<HTMLElement>("[data-testid^='cart-line-']"));
  const index = lines.indexOf(removedLine);
  const neighbour = index >= 0 ? (lines[index + 1] ?? lines[index - 1]) : null;
  return neighbour?.querySelector<HTMLElement>("[data-cart-line-focus]") ?? null;
}

function focusable(node: HTMLElement | null): HTMLElement | null {
  if (!node) {
    return null;
  }
  if (!node.hasAttribute("tabindex")) {
    node.setAttribute("tabindex", "-1");
  }
  return node;
}

/** Focus the picked target if it is still attached, else the empty panel, else the heading. */
export function focusAfterCartLineRemove(target: HTMLElement | null): void {
  const candidate =
    (target && target.isConnected ? target : null) ??
    document.querySelector<HTMLElement>(CART_EMPTY_FOCUS_SELECTOR) ??
    document.querySelector<HTMLElement>(CART_HEADING_SELECTOR);
  focusable(candidate)?.focus({ preventScroll: false });
}
