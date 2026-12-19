// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { afterEach, describe, expect, it } from "vitest";

import { CHECKOUT_STEP_FOCUS_SELECTOR, focusCheckoutStep } from "./focus-checkout-step";

afterEach(() => {
  document.body.innerHTML = "";
});

describe("focusCheckoutStep", () => {
  it("focuses the checkout step heading inside the container", () => {
    document.body.innerHTML = `
      <div>
        <h2 data-checkout-step-focus tabindex="-1">Delivery or pickup?</h2>
      </div>
    `;
    const container = document.body.firstElementChild as HTMLElement;
    focusCheckoutStep(container);
    expect(document.activeElement).toHaveAttribute("data-checkout-step-focus", "");
    expect(CHECKOUT_STEP_FOCUS_SELECTOR).toBe("[data-checkout-step-focus]");
  });
});
