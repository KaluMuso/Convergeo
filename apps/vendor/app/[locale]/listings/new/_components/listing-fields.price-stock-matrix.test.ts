import { describe, expect, it } from "vitest";

import vendorMessages from "../../../../../../../packages/i18n/messages/en/vendor.json";

import {
  DEFAULT_LISTING_FIELDS,
  listingFieldErrors,
  parseListingFieldValues,
  type ListingFieldLabels,
} from "./listing-fields";
import { isValidZmwDecimal, zmwDecimalToNgwee } from "../_lib/money";

const labels: ListingFieldLabels = {
  ...vendorMessages.listings.fields,
  required: vendorMessages.listings.errors.required,
  standaloneClassHint: vendorMessages.listings.fields.standaloneClassHint,
  classHintD: vendorMessages.listings.fields.classHintD,
  classHintE: vendorMessages.listings.fields.classHintE,
  fulfilmentLabel: vendorMessages.listings.fields.fulfilmentLabel,
  fulfilmentStocked: vendorMessages.listings.fields.fulfilmentStocked,
  fulfilmentMadeToOrder: vendorMessages.listings.fields.fulfilmentMadeToOrder,
  fulfilmentPerOrder: vendorMessages.listings.fields.fulfilmentPerOrder,
  fulfilmentModeHelp: vendorMessages.listings.fields.fulfilmentModeHelp,
  leadTimeLabel: vendorMessages.listings.fields.leadTimeLabel,
  capacityLabel: vendorMessages.listings.fields.capacityLabel,
  stockLockedHint: vendorMessages.listings.fields.stockLockedHint,
};

function fieldsWith(patch: Partial<typeof DEFAULT_LISTING_FIELDS>) {
  return { ...DEFAULT_LISTING_FIELDS, ...patch };
}

describe("add-product price input parsing", () => {
  it.each([
    ["1,234.56", true, 123_456],
    ["  250.5  ", true, 25_050],
    ["0", false, null],
    ["-10", false, null],
    ["abc", false, null],
    ["12 34", false, null],
  ])("treats price %j as valid=%s", (raw, valid, ngwee) => {
    expect(isValidZmwDecimal(raw)).toBe(valid);
    if (valid && ngwee !== null) {
      expect(zmwDecimalToNgwee(raw)).toBe(ngwee);
    }
    const errors = listingFieldErrors(fieldsWith({ priceZmw: raw }), labels);
    if (valid) {
      expect(errors.price_ngwee).toBeUndefined();
    } else {
      expect(errors.price_ngwee).toBe(vendorMessages.listings.fields.priceInvalid);
    }
  });
});

describe("add-product stock quantity validation", () => {
  it.each([
    ["0", true],
    ["12", true],
    ["1,000", false],
    ["10 ", false],
    ["-3", false],
    ["lots", false],
  ])("stock qty %j is accepted=%s", (stockQty, accepted) => {
    const values = fieldsWith({
      stockMode: "tracked",
      stockQty,
      priceZmw: "10",
    });
    const errors = listingFieldErrors(values, labels);
    if (accepted) {
      expect(errors.stock_qty).toBeUndefined();
      expect(parseListingFieldValues(values).stockQty).toBe(Number(stockQty));
    } else {
      expect(errors.stock_qty).toBe(vendorMessages.listings.errors.required);
    }
  });
});
