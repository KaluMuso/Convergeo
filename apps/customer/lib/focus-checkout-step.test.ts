// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  CHECKOUT_STEP_FOCUS_SELECTOR,
  focusCheckoutStep,
  scheduleFocusCheckoutStep,
} from "./focus-checkout-step";

beforeEach(() => {
  // jsdom does not implement scrolling.
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
});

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

  it("takes the page back to the top without a second scroll from the focus", () => {
    const scrollTo = vi.mocked(window.scrollTo);
    document.body.innerHTML = `<div><h2 data-checkout-step-focus tabindex="-1">Pay</h2></div>`;
    const heading = document.querySelector<HTMLElement>("h2")!;
    const focus = vi.spyOn(heading, "focus");
    focusCheckoutStep(document.body.firstElementChild as HTMLElement);
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
    expect(scrollTo).toHaveBeenCalledWith({ top: 0, left: 0, behavior: "auto" });
  });

  it("does nothing when there is no container", () => {
    const scrollTo = vi.mocked(window.scrollTo);
    focusCheckoutStep(null);
    expect(scrollTo).not.toHaveBeenCalled();
  });
});

describe("scheduleFocusCheckoutStep", () => {
  it("waits until the lazy step heading mounts, then focuses it once", async () => {
    const scrollTo = vi.mocked(window.scrollTo);
    document.body.innerHTML = `<div id="surface"><p>Loading</p></div>`;
    const surface = document.getElementById("surface") as HTMLElement;
    const cancel = scheduleFocusCheckoutStep(surface);
    await new Promise<void>((resolve) => {
      requestAnimationFrame(() => {
        const heading = document.createElement("h2");
        heading.setAttribute("data-checkout-step-focus", "");
        heading.tabIndex = -1;
        heading.textContent = "How you will pay";
        surface.innerHTML = "";
        surface.append(heading);
        requestAnimationFrame(() => resolve());
      });
    });
    await vi.waitFor(() => {
      expect(document.activeElement).toHaveAttribute("data-checkout-step-focus", "");
    });
    expect(scrollTo).toHaveBeenCalledWith({ top: 0, left: 0, behavior: "auto" });
    cancel();
  });
});
