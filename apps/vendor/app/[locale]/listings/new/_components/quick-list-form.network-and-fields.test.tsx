// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../../packages/i18n/messages/en/vendor.json";

import { QuickListForm } from "./quick-list-form";

import type { CategoryOption, ListingCreateResponse } from "../_lib/types";

const category: CategoryOption = {
  id: "50000000-0000-0000-0000-000000000001",
  name: "Synthetic category",
  commission_key: "default",
  commission: { category_key: "default", rate_bps: 500, rate_percent: 5 },
};

function makeClient() {
  return {
    listCategories: vi.fn().mockResolvedValue([category]),
    createListing: vi.fn(),
    suggestProducts: vi.fn(),
    getCanonicalPreview: vi.fn(),
  };
}

function labels() {
  return {
    ...vendorMessages.listings.quickList,
    categoryLabel: vendorMessages.listings.newCanonical.categoryLabel,
    categoryPlaceholder: vendorMessages.listings.newCanonical.categoryPlaceholder,
    catalogLabel: vendorMessages.listings.tabs.attach,
    fields: {
      ...vendorMessages.listings.fields,
      required: vendorMessages.listings.errors.required,
    },
    submitError: vendorMessages.listings.errors.submitFailed,
    network: vendorMessages.submitErrors.network,
    serverFallback: vendorMessages.submitErrors.serverFallback,
    draftInvalid: vendorMessages.listings.errors.draftInvalid,
    fieldErrors: vendorMessages.listings.fieldErrors,
    errorsByCode: {
      prohibited_listing: vendorMessages.listings.errors.prohibitedListing,
    },
    standaloneRequired: vendorMessages.listings.errors.standalone_required,
    required: vendorMessages.listings.errors.required,
    moreDetails: vendorMessages.listings.quickList.moreDetails,
  };
}

function input(label: string) {
  return screen.getByLabelText(label, { exact: false });
}

async function fillMinimalDraft() {
  await waitFor(() => expect(screen.getByRole("option", { name: category.name })).toBeTruthy());
  fireEvent.change(input(vendorMessages.listings.quickList.titleLabel), {
    target: { value: "Synthetic lamp" },
  });
  fireEvent.change(input(vendorMessages.listings.newCanonical.categoryLabel), {
    target: { value: category.id },
  });
  fireEvent.change(input(vendorMessages.listings.quickList.descriptionLabel), {
    target: { value: "A clean synthetic lamp for desk lighting tests." },
  });
  fireEvent.change(input(vendorMessages.listings.fields.priceLabel), {
    target: { value: "99.99" },
  });
}

afterEach(() => {
  cleanup();
});

describe("QuickList save failure UX", () => {
  it("keeps typed fields and blames the connection when the save never reaches the server", async () => {
    const client = makeClient();
    client.createListing.mockRejectedValueOnce(
      new ApiError("network_error", "offline", { status: 0 }),
    );
    const onError = vi.fn();
    render(
      createElement(QuickListForm, {
        client,
        wholesaleEnabled: false,
        showProductClassSelect: false,
        onSuccess: vi.fn(),
        onError,
        onRequestCatalog: vi.fn(),
        labels: labels(),
      }),
    );
    await fillMinimalDraft();
    fireEvent.click(
      screen.getByRole("button", { name: vendorMessages.listings.quickList.saveDraft }),
    );
    await waitFor(() => expect(onError).toHaveBeenCalled());
    expect(onError.mock.calls[0]?.[0]).toContain(vendorMessages.submitErrors.network);
    expect((input(vendorMessages.listings.quickList.titleLabel) as HTMLInputElement).value).toBe(
      "Synthetic lamp",
    );
    client.createListing.mockResolvedValueOnce({
      listing_id: "60000000-0000-0000-0000-000000000001",
      mode: "quick_list",
      status: "draft",
      product_id: null,
      product_status: null,
      commission: null,
      requires_evidence: false,
    } satisfies ListingCreateResponse);
    fireEvent.click(
      screen.getByRole("button", { name: vendorMessages.listings.quickList.saveDraft }),
    );
    await waitFor(() => expect(client.createListing).toHaveBeenCalledTimes(2));
  });

  it("shows server field errors beside the matching inputs", async () => {
    const client = makeClient();
    client.createListing.mockRejectedValueOnce(
      new ApiError("listing_draft_invalid", "bad", {
        status: 422,
        details: {
          fields: [
            {
              field: "price_ngwee",
              code: "other",
              message: "Synthetic price too low for this category",
            },
            {
              field: "description",
              code: "description_too_short",
              message: "ignored raw",
            },
          ],
        },
      }),
    );
    const onError = vi.fn();
    render(
      createElement(QuickListForm, {
        client,
        wholesaleEnabled: false,
        showProductClassSelect: false,
        onSuccess: vi.fn(),
        onError,
        onRequestCatalog: vi.fn(),
        labels: labels(),
      }),
    );
    await fillMinimalDraft();
    fireEvent.click(
      screen.getByRole("button", { name: vendorMessages.listings.quickList.saveDraft }),
    );
    await waitFor(() => expect(onError).toHaveBeenCalled());
    expect(screen.getByText("Synthetic price too low for this category")).toBeVisible();
    expect(
      screen.getByText(vendorMessages.listings.fieldErrors.description_too_short),
    ).toBeVisible();
  });
});
