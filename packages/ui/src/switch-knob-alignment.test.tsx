// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { Switch } from "./switch";

afterEach(cleanup);

function switchKnob(container: HTMLElement): HTMLElement {
  const touchTarget = container.querySelector("label > span.relative.inline-flex.min-h-11");
  expect(touchTarget).not.toBeNull();
  const decorative = touchTarget?.querySelectorAll(":scope > span[aria-hidden=true]");
  expect(decorative?.length).toBe(2);
  return decorative?.[1] as HTMLElement;
}

describe("Switch knob alignment", () => {
  it("anchors the knob to the track vertical center inside the 44px touch wrapper", () => {
    const { container } = render(<Switch id="sync" label="Sync inventory" defaultChecked />);
    const knob = switchKnob(container);

    expect(knob).toHaveClass("top-1/2", "-translate-y-1/2");
    expect(knob).not.toHaveClass("top-0.5");

    const touchTarget = container.querySelector("label > span.relative.inline-flex.min-h-11");
    expect(touchTarget).toHaveClass("min-h-11", "min-w-11", "items-center");
  });
});
