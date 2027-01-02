// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { Switch } from "./switch";

afterEach(cleanup);

describe("Switch touch target", () => {
  it("wraps the control in at least a 44px hit area", () => {
    const { container } = render(<Switch id="pref" label="Email alerts" />);
    const trackWrap = container.querySelector("label > span");
    expect(trackWrap).toHaveClass("min-h-11", "min-w-11");
  });
});
