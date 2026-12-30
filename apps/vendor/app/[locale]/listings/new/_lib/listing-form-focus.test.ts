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
});
