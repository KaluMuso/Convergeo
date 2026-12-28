/** Selector for the active checkout step heading (keyboard focus target). */
export const CHECKOUT_STEP_FOCUS_SELECTOR = "[data-checkout-step-focus]";

export const checkoutStepHeadingClassName =
  "font-display text-h2 text-display-ink outline-none focus-visible:shadow-focusRing";

export function checkoutStepHeadingProps(extraClassName?: string): {
  "data-checkout-step-focus": true;
  tabIndex: -1;
  className: string;
} {
  return {
    "data-checkout-step-focus": true,
    tabIndex: -1,
    className: extraClassName
      ? `${checkoutStepHeadingClassName} ${extraClassName}`
      : checkoutStepHeadingClassName,
  };
}

/**
 * Moves to a new checkout step: focus goes to the step heading (for keyboard and screen reader
 * users), and the page returns to the top so the stepper and the new step are in view. The
 * focus call does not scroll by itself, so the page jumps once, straight to the top, not to
 * wherever the heading happens to sit. Call it only when the step changes, never on first load.
 */
export function focusCheckoutStep(container: HTMLElement | null | undefined): void {
  if (!container) {
    return;
  }
  const target = container.querySelector<HTMLElement>(CHECKOUT_STEP_FOCUS_SELECTOR);
  target?.focus({ preventScroll: true });
  if (typeof window !== "undefined" && typeof window.scrollTo === "function") {
    window.scrollTo({ top: 0, left: 0, behavior: "auto" });
  }
}
