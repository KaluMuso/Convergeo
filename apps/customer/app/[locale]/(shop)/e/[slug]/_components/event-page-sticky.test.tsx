/** @vitest-environment jsdom */
import { render, screen, act } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EventPageSticky } from "./event-page-sticky";
import { EVENT_TICKET_PICKER_ID } from "./event-sticky-cta";

const labels = { ariaLabel: "Buy tickets", cta: "Get tickets", free: "Free", soldOut: "Sold out" };

describe("EventPageSticky", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  it("shows the bar once the ticket picker is scrolled out of view", () => {
    let report: ((entries: { isIntersecting: boolean }[]) => void) | undefined;
    const observe = vi.fn();
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(callback: typeof report) {
          report = callback;
        }
        observe = observe;
        disconnect() {}
      },
    );
    const picker = document.body.appendChild(document.createElement("div"));
    picker.id = EVENT_TICKET_PICKER_ID;

    render(<EventPageSticky priceLine="K50.00" isSoldOut={false} isFree={false} labels={labels} />);

    expect(observe).toHaveBeenCalledWith(picker);
    act(() => report?.([{ isIntersecting: false }]));
    expect(screen.getByTestId("event-sticky-cta")).toBeTruthy();
  });
});
