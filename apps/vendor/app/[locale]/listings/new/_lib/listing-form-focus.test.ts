// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import {
  ATTACH_FIELD_FOCUS_ORDER,
  focusFirstListingFieldError,
  listingFieldDomId,
} from "./listing-form-focus";

describe("listingFieldDomId", () => {
  it("builds stable ids for error keys", () => {
    expect(listingFieldDomId("price_ngwee")).toBe("listing-field-price_ngwee");
  });
});

describe("focusFirstListingFieldError", () => {
  it("focuses the first invalid field in tab order", () => {
    document.body.innerHTML = `
      <input id="${listingFieldDomId("stock_qty")}" />
      <input id="${listingFieldDomId("price_ngwee")}" />
    `;
    const price = document.getElementById(listingFieldDomId("price_ngwee")) as HTMLInputElement;
    price.focus();

    const key = focusFirstListingFieldError(
      { stock_qty: "required", price_ngwee: "invalid" },
      ATTACH_FIELD_FOCUS_ORDER,
    );

    expect(key).toBe("price_ngwee");
    expect(document.activeElement).toBe(price);
  });

  it("focuses the first enabled control inside a group anchor", () => {
    document.body.innerHTML = `
      <div data-listing-field="fulfilment_options" role="group">
        <label><input type="checkbox" /> Lusaka</label>
        <label><input type="checkbox" /> Shop</label>
      </div>
    `;
    const firstCheckbox = document.querySelector<HTMLInputElement>(
      '[data-listing-field="fulfilment_options"] input',
    );

    const key = focusFirstListingFieldError(
      { fulfilment_options: "Pick one" },
      ATTACH_FIELD_FOCUS_ORDER,
    );

    expect(key).toBe("fulfilment_options");
    expect(document.activeElement).toBe(firstCheckbox);
  });
});
