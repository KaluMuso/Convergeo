import { describe, expect, it } from "vitest";

import {
  isPathAvailable,
  availabilityFromConfig,
  filterAvailable,
  isVerticalAvailable,
  UNAVAILABLE,
  verticalOfKind,
} from "./storefront-availability";

describe("storefront availability", () => {
  it("fails closed", () => {
    expect(UNAVAILABLE).toEqual({ services: false, events: false });
    expect(availabilityFromConfig({ servicesLive: false, eventsLive: false })).toEqual(UNAVAILABLE);
  });

  it("opens each vertical independently", () => {
    const a = availabilityFromConfig({ servicesLive: true, eventsLive: false });
    expect(isVerticalAvailable(a, "services")).toBe(true);
    expect(isVerticalAvailable(a, "events")).toBe(false);
  });

  it("maps result kinds to verticals", () => {
    expect(verticalOfKind("service")).toBe("services");
    expect(verticalOfKind("Event")).toBe("events");
    expect(verticalOfKind("product")).toBeNull();
    expect(verticalOfKind(undefined)).toBeNull();
  });

  it("filters closed verticals but keeps everything else", () => {
    const items = [{ kind: "product" }, { kind: "service" }, { kind: "event" }, { kind: "vendor" }];
    const closed = filterAvailable(items, UNAVAILABLE, (i) => i.kind);
    expect(closed.map((i) => i.kind)).toEqual(["product", "vendor"]);
    const open = filterAvailable(
      items,
      availabilityFromConfig({ servicesLive: true, eventsLive: true }),
      (i) => i.kind,
    );
    expect(open).toHaveLength(4);
  });
});

describe("isPathAvailable", () => {
  const closed = { services: false, events: false };
  it("blocks closed-vertical paths with or without a locale prefix", () => {
    expect(isPathAvailable("/en/services/plumbers", closed)).toBe(false);
    expect(isPathAvailable("/events/music?x=1", closed)).toBe(false);
    expect(isPathAvailable("/en/c/phones", closed)).toBe(true);
  });
  it("allows them when the vertical is open", () => {
    expect(isPathAvailable("/en/services/plumbers", { services: true, events: false })).toBe(true);
  });
});
