// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { afterEach, describe, expect, it } from "vitest";

import { focusAfterCartLineRemove } from "./focus-after-cart-line-remove";

afterEach(() => {
  document.body.innerHTML = "";
});

describe("focusAfterCartLineRemove", () => {
  it("moves focus to the next cart line title", () => {
    document.body.innerHTML = `
      <div id="lines">
        <article data-testid="cart-line-a">
          <h3 data-cart-line-focus tabindex="-1">First</h3>
        </article>
        <article data-testid="cart-line-b">
          <h3 data-cart-line-focus tabindex="-1">Second</h3>
        </article>
      </div>
    `;
    const removed = document.querySelector<HTMLElement>('[data-testid="cart-line-a"]');
    focusAfterCartLineRemove(removed);
    expect(document.activeElement?.textContent).toBe("Second");
  });
});
