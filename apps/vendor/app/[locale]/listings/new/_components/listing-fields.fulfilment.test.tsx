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
  vi.unstubAllEnvs();
  cleanup();
});

describe("ListingFields fulfilment options", () => {
  it("defaults to Lusaka delivery only (shop pickup not pre-selected)", () => {
    expect(DEFAULT_LISTING_FIELDS.fulfilmentOptions).toEqual(["lusaka_delivery"]);
  });

  function renderFields() {
    render(
      createElement(ListingFields, {
        values: DEFAULT_LISTING_FIELDS,
        onChange: vi.fn(),
        wholesaleEnabled: false,
        labels: listingFieldLabelProps(),
      }),
    );
  }

  it("pilot: shows a plain Lusaka-delivery line, no pickup choices", () => {
    renderFields();
    expect(screen.getByTestId("listing-fulfilment-lusaka-only").textContent).toBe(
      "We deliver in Lusaka for you.",
    );
    expect(screen.queryByLabelText(vendorMessages.listings.fields.optionPickupShop)).toBeNull();
    expect(
      screen.queryByLabelText(vendorMessages.listings.fields.optionPickupNationwide),
    ).toBeNull();
  });

  it("flag on: offers shop pickup (unticked) but never nationwide pickup", () => {
    vi.stubEnv("NEXT_PUBLIC_VENDOR_SHOP_PICKUP_ENABLED", "true");
    renderFields();
    const shop = screen.getByLabelText(vendorMessages.listings.fields.optionPickupShop);
    expect((shop as HTMLInputElement).checked).toBe(false);
    expect(
      screen.queryByLabelText(vendorMessages.listings.fields.optionPickupNationwide),
    ).toBeNull();
    const delivery = screen.getByLabelText(vendorMessages.listings.fields.optionLusakaDelivery);
    expect((delivery as HTMLInputElement).checked).toBe(true);
  });
});
