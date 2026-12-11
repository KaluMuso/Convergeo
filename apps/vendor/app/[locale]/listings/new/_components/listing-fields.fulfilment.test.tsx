import { cleanup, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../../packages/i18n/messages/en/vendor.json";

import { DEFAULT_LISTING_FIELDS, ListingFields } from "./listing-fields";

function listingFieldLabelProps() {
  return {
    ...vendorMessages.listings.fields,
    required: vendorMessages.listings.errors.required,
    evidenceDraftNotice: vendorMessages.listings.quickList.draftNotice,
    saveDraft: vendorMessages.listings.quickList.saveDraft,
    savingDraft: vendorMessages.listings.quickList.savingDraft,
  };
}

afterEach(() => {
  cleanup();
});

describe("ListingFields fulfilment options", () => {
  it("defaults to Lusaka delivery only (shop pickup not pre-selected)", () => {
    expect(DEFAULT_LISTING_FIELDS.fulfilmentOptions).toEqual(["lusaka_delivery"]);
  });

  it("does not offer nationwide pickup on the form", () => {
    render(
      createElement(ListingFields, {
        values: DEFAULT_LISTING_FIELDS,
        onChange: vi.fn(),
        wholesaleEnabled: false,
        labels: listingFieldLabelProps(),
      }),
    );
    expect(
      screen.queryByLabelText(vendorMessages.listings.fields.optionPickupNationwide),
    ).toBeNull();
    const shop = screen.getByLabelText(vendorMessages.listings.fields.optionPickupShop);
    expect((shop as HTMLInputElement).checked).toBe(false);
    const delivery = screen.getByLabelText(vendorMessages.listings.fields.optionLusakaDelivery);
    expect((delivery as HTMLInputElement).checked).toBe(true);
  });
});
