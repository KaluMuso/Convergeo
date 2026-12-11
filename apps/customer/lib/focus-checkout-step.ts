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

export function focusCheckoutStep(container: HTMLElement | null | undefined): void {
  if (!container) {
    return;
  }
  const target = container.querySelector<HTMLElement>(CHECKOUT_STEP_FOCUS_SELECTOR);
  target?.focus({ preventScroll: false });
}
