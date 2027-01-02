// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, createEvent, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AdTracker } from "./ad-tracker";

import type { AdCreative } from "./feed-types";

vi.mock("./ad-events", () => ({ recordAdEvent: vi.fn() }));
vi.mock("./outside-ad-sheet", () => ({
  default: () => <div data-testid="outside-sheet" />,
}));

const ad: AdCreative = {
  placement_id: "11111111-1111-4111-8111-111111111111",
  advertiser_name: "Acme Ltd",
  image_public_id: "ads/acme",
  headline: "Acme phones",
  body: null,
  cta_label: "Shop now",
  cta_href: "https://example.com/",
  external: true,
  sponsored: true,
};

function clickAdvert() {
  render(
    <AdTracker placementId={ad.placement_id} outsideAd={ad}>
      <a href="https://example.com/">Acme phones</a>
    </AdTracker>,
  );
  const link = screen.getByRole("link", { name: "Acme phones" });
  const event = createEvent.click(link);
  fireEvent(link, event);
  return event;
}

describe("AdTracker outside adverts", () => {
  const original = HTMLDialogElement.prototype.showModal;

  beforeEach(() => {
    window.history.replaceState(null, "", "/");
  });
  afterEach(() => {
    cleanup();
    Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
      configurable: true,
      writable: true,
      value: original,
    });
  });

  it("lets the advert link open normally when the browser has no showModal", () => {
    Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
      configurable: true,
      writable: true,
      value: undefined,
    });
    const event = clickAdvert();
    expect(event.defaultPrevented).toBe(false);
    expect(screen.queryByTestId("outside-sheet")).toBeNull();
    expect(window.history.state).toBeNull();
  });

  it("still shows the leave-site sheet when native dialogs are supported", async () => {
    Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
      configurable: true,
      writable: true,
      value: vi.fn(),
    });
    const event = clickAdvert();
    expect(event.defaultPrevented).toBe(true);
    expect(await screen.findByTestId("outside-sheet")).toBeInTheDocument();
  });
});
