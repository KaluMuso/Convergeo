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
  it("scrolls to the top before the lazy step heading mounts", () => {
    const scrollTo = vi.mocked(window.scrollTo);
    document.body.innerHTML = `<div id="surface"><p>Loading</p></div>`;
    const surface = document.getElementById("surface") as HTMLElement;
    const cancel = scheduleFocusCheckoutStep(surface);
    expect(scrollTo).toHaveBeenCalledWith({ top: 0, left: 0, behavior: "auto" });
    expect(document.activeElement).not.toHaveAttribute("data-checkout-step-focus");
    cancel();
  });

  it("waits until the lazy step heading mounts, then focuses it once", async () => {
    const scrollTo = vi.mocked(window.scrollTo);
    document.body.innerHTML = `<div id="surface"><p>Loading</p></div>`;
    const surface = document.getElementById("surface") as HTMLElement;
    const cancel = scheduleFocusCheckoutStep(surface);
    expect(scrollTo).toHaveBeenCalledTimes(1);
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
    expect(scrollTo).toHaveBeenCalledTimes(1);
    cancel();
  });

  it("still focuses the heading when it mounts about five seconds later", async () => {
    vi.useFakeTimers();
    const scrollTo = vi.mocked(window.scrollTo);
    document.body.innerHTML = `<div id="surface"><p>Loading</p></div>`;
    const surface = document.getElementById("surface") as HTMLElement;
    const cancel = scheduleFocusCheckoutStep(surface);
    expect(scrollTo).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(5_000);

    const heading = document.createElement("h2");
    heading.setAttribute("data-checkout-step-focus", "");
    heading.tabIndex = -1;
    heading.textContent = "Review your order";
    surface.innerHTML = "";
    surface.append(heading);

    await vi.waitFor(() => {
      expect(document.activeElement).toHaveAttribute("data-checkout-step-focus", "");
    });
    expect(scrollTo).toHaveBeenCalledTimes(1);
    cancel();
    vi.useRealTimers();
  });

  it("does not move focus when the buyer has already focused a field in the step", async () => {
    const scrollTo = vi.mocked(window.scrollTo);
    document.body.innerHTML = `<div id="surface"><input id="field" type="text" /></div>`;
    const surface = document.getElementById("surface") as HTMLElement;
    const field = document.getElementById("field") as HTMLInputElement;
    field.focus();

    const cancel = scheduleFocusCheckoutStep(surface);

    const heading = document.createElement("h2");
    heading.setAttribute("data-checkout-step-focus", "");
    heading.tabIndex = -1;
    heading.textContent = "Delivery or pickup?";
    surface.prepend(heading);

    await new Promise<void>((resolve) => {
      requestAnimationFrame(() => resolve());
    });

    expect(document.activeElement).toBe(field);
    expect(scrollTo).toHaveBeenCalledTimes(1);
    cancel();
  });
});
