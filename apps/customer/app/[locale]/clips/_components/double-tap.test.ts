import { describe, expect, it } from "vitest";

import { createDoubleTapDetector } from "./double-tap";

describe("double-tap to like", () => {
  it("counts two quick taps on the same spot", () => {
    const isDouble = createDoubleTapDetector();
    expect(isDouble({ x: 100, y: 200, t: 0 })).toBe(false);
    expect(isDouble({ x: 110, y: 205, t: 250 })).toBe(true);
  });

  it("ignores taps too far apart in time", () => {
    const isDouble = createDoubleTapDetector();
    isDouble({ x: 100, y: 200, t: 0 });
    expect(isDouble({ x: 100, y: 200, t: 400 })).toBe(false);
  });

  it("ignores taps too far apart on screen", () => {
    const isDouble = createDoubleTapDetector();
    isDouble({ x: 100, y: 200, t: 0 });
    expect(isDouble({ x: 100, y: 300, t: 100 })).toBe(false);
  });

  it("starts a new pair after a double-tap", () => {
    const isDouble = createDoubleTapDetector();
    isDouble({ x: 0, y: 0, t: 0 });
    expect(isDouble({ x: 0, y: 0, t: 100 })).toBe(true);
    expect(isDouble({ x: 0, y: 0, t: 200 })).toBe(false);
    expect(isDouble({ x: 0, y: 0, t: 300 })).toBe(true);
  });
});
