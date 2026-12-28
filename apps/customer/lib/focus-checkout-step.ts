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

function scrollCheckoutToTop(): void {
  if (typeof window !== "undefined" && typeof window.scrollTo === "function") {
    try {
      window.scrollTo({ top: 0, left: 0, behavior: "auto" });
    } catch {
      // jsdom exposes scrollTo but does not implement it unless tests stub it.
    }
  }
}

/**
 * Moves to a new checkout step: focus goes to the step heading (for keyboard and screen reader
 * users), and the page returns to the top so the stepper and the new step are in view. The
 * focus call does not scroll by itself, so the page jumps once, straight to the top, not to
 * wherever the heading happens to sit. Call it only when the step changes, never on first load.
 */
function moveFocusToCheckoutStepHeading(container: HTMLElement): void {
  const target = container.querySelector<HTMLElement>(CHECKOUT_STEP_FOCUS_SELECTOR);
  if (!target) {
    return;
  }
  target.focus({ preventScroll: true });
  scrollCheckoutToTop();
}

function buyerHasFocusInCheckoutStep(container: HTMLElement): boolean {
  const active = document.activeElement;
  if (!(active instanceof HTMLElement) || active === document.body) {
    return false;
  }
  if (!container.contains(active)) {
    return false;
  }
  return !active.matches(CHECKOUT_STEP_FOCUS_SELECTOR);
}

export function focusCheckoutStep(container: HTMLElement | null | undefined): void {
  if (!container) {
    return;
  }
  moveFocusToCheckoutStepHeading(container);
}

/**
 * Like {@link focusCheckoutStep}, but scrolls to the top immediately and waits for the step
 * surface to mount (lazy chunks) before moving focus. Returns a cancel function for effect
 * clean-up when the step changes or the page closes.
 */
export function scheduleFocusCheckoutStep(container: HTMLElement | null | undefined): () => void {
  if (!container) {
    return () => {};
  }

  scrollCheckoutToTop();

  let cancelled = false;
  let observer: MutationObserver | null = null;

  const finish = () => {
    observer?.disconnect();
    observer = null;
  };

  const tryFocusHeading = (): boolean => {
    if (cancelled) {
      return true;
    }
    const target = container.querySelector<HTMLElement>(CHECKOUT_STEP_FOCUS_SELECTOR);
    if (!target) {
      return false;
    }
    if (buyerHasFocusInCheckoutStep(container)) {
      return true;
    }
    target.focus({ preventScroll: true });
    return true;
  };

  if (tryFocusHeading()) {
    return () => {
      cancelled = true;
      finish();
    };
  }

  observer = new MutationObserver(() => {
    if (tryFocusHeading()) {
      finish();
    }
  });
  observer.observe(container, { childList: true, subtree: true });

  return () => {
    cancelled = true;
    finish();
  };
}
