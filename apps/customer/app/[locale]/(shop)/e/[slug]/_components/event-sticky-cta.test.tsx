// @vitest-environment jsdom
import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EventStickyCta } from "./event-sticky-cta";

vi.mock("next/link", () => ({ default: "a" }));

afterEach(() => vi.unstubAllGlobals());

describe("EventStickyCta chrome", () => {
  it("renders as a solid chrome bottom bar when the ticket picker is off screen", () => {
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(cb: (e: { isIntersecting: boolean }[]) => void) {
          queueMicrotask(() => cb([{ isIntersecting: false }]));
        }
        observe() {}
        disconnect() {}
      },
    );
    const el = document.createElement("div");
    const { findByTestId } = render(
      <EventStickyCta
        priceLine="K50"
        isSoldOut={false}
        isFree={false}
        observeRef={{ current: el }}
        labels={{ ariaLabel: "Tickets", cta: "Get tickets", free: "Free", soldOut: "Sold out" }}
      />,
    );
    return findByTestId("event-sticky-cta").then((bar) => {
      expect(bar.className).toContain("v-chrome v-chrome--bottom");
      expect(bar.className).not.toContain("bg-surface/95");
      expect(bar.className).not.toContain("glass");
    });
  });
});
