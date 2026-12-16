// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { afterEach, describe, expect, it } from "vitest";

import { focusAfterCartLineRemove, pickCartLineFocusTarget } from "./focus-after-cart-line-remove";

afterEach(() => {
  document.body.innerHTML = "";
});

const twoLines = `
  <h1 id="cart-title">Cart</h1>
  <div id="lines">
    <article data-testid="cart-line-a"><h3 data-cart-line-focus tabindex="-1">First</h3></article>
    <article data-testid="cart-line-b"><h3 data-cart-line-focus tabindex="-1">Second</h3></article>
  </div>
`;

describe("focusAfterCartLineRemove", () => {
  it("moves focus to the next cart line title", () => {
    document.body.innerHTML = twoLines;
    const removed = document.querySelector<HTMLElement>('[data-testid="cart-line-a"]');
    const target = pickCartLineFocusTarget(removed);
    removed?.remove();
    focusAfterCartLineRemove(target);
    expect(document.activeElement?.textContent).toBe("Second");
  });

  it("picks the target before the line unmounts, so it survives the removal", () => {
    document.body.innerHTML = twoLines;
    const removed = document.querySelector<HTMLElement>('[data-testid="cart-line-b"]');
    const target = pickCartLineFocusTarget(removed);
    // The whole list re-renders: the removed line and its container are unmounted.
    document.querySelector("#lines")?.remove();
    expect(removed?.isConnected).toBe(false);
    focusAfterCartLineRemove(target);
    expect(document.activeElement?.id).toBe("cart-title");
  });

  it("falls back to the empty-cart panel when the last line is removed", () => {
    document.body.innerHTML = `
      <h1 id="cart-title">Cart</h1>
      <div id="lines"><article data-testid="cart-line-a"><h3 data-cart-line-focus tabindex="-1">Only</h3></article></div>
    `;
    const removed = document.querySelector<HTMLElement>('[data-testid="cart-line-a"]');
    const target = pickCartLineFocusTarget(removed);
    expect(target).toBeNull();
    document.querySelector("#lines")?.remove();
    document.body.insertAdjacentHTML(
      "beforeend",
      '<section id="empty" data-cart-empty-focus tabindex="-1">Empty</section>',
    );
    focusAfterCartLineRemove(target);
    expect(document.activeElement?.id).toBe("empty");
  });
});
