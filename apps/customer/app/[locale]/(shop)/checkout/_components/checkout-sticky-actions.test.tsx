// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";

import { CheckoutStickyActions } from "./checkout-sticky-actions";

import type { Root } from "react-dom/client";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

let root: Root | undefined;
let container: HTMLDivElement | undefined;

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  root = undefined;
  container = undefined;
});

describe("CheckoutStickyActions", () => {
  it("renders sticky action shell", async () => {
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    await act(async () => {
      root?.render(
        <CheckoutStickyActions>
          <button type="button">Continue</button>
        </CheckoutStickyActions>,
      );
    });
    expect(container.querySelector("[data-testid='checkout-sticky-actions']")).toBeTruthy();
    expect(container.textContent).toContain("Continue");
  });
});
