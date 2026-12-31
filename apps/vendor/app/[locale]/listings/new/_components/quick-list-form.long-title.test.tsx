// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../../packages/i18n/messages/en/vendor.json";

import { QuickListForm } from "./quick-list-form";

import type { CategoryOption, ListingCreateResponse } from "../_lib/types";

const category: CategoryOption = {
  id: "70000000-0000-0000-0000-000000000001",
  name: "Synthetic category",
  commission_key: "default",
  commission: { category_key: "default", rate_bps: 500, rate_percent: 5 },
};

const longTitle = `Synthetic ${"desk lamp ".repeat(40)}`.trim();

afterEach(() => cleanup());

describe("QuickList very long product name", () => {
  it("sends the full trimmed title on save", async () => {
    const client = {
      listCategories: vi.fn().mockResolvedValue([category]),
      createListing: vi.fn().mockResolvedValue({
        listing_id: "80000000-0000-0000-0000-000000000001",
        mode: "quick_list",
        status: "draft",
        product_id: null,
        product_status: null,
        commission: null,
        requires_evidence: false,
      } satisfies ListingCreateResponse),
      suggestProducts: vi.fn(),
      getCanonicalPreview: vi.fn(),
    };
    const onSuccess = vi.fn();
    render(
      createElement(QuickListForm, {
        client,
        wholesaleEnabled: false,
        showProductClassSelect: false,
        onSuccess,
        onError: vi.fn(),
        onRequestCatalog: vi.fn(),
        labels: {
          ...vendorMessages.listings.quickList,
          categoryLabel: vendorMessages.listings.newCanonical.categoryLabel,
          categoryPlaceholder: vendorMessages.listings.newCanonical.categoryPlaceholder,
          catalogLabel: vendorMessages.listings.tabs.attach,
          fields: {
            ...vendorMessages.listings.fields,
            required: vendorMessages.listings.errors.required,
          },
          submitError: vendorMessages.listings.errors.submitFailed,
          standaloneRequired: vendorMessages.listings.errors.standalone_required,
          required: vendorMessages.listings.errors.required,
          moreDetails: vendorMessages.listings.quickList.moreDetails,
        },
      }),
    );
    await waitFor(() => expect(screen.getByRole("option", { name: category.name })).toBeTruthy());
    const titleInput = screen.getByLabelText(vendorMessages.listings.quickList.titleLabel, {
      exact: false,
    }) as HTMLInputElement;
    fireEvent.change(titleInput, { target: { value: `  ${longTitle}  ` } });
    fireEvent.change(
      screen.getByLabelText(vendorMessages.listings.newCanonical.categoryLabel, { exact: false }),
      { target: { value: category.id } },
    );
    fireEvent.change(
      screen.getByLabelText(vendorMessages.listings.quickList.descriptionLabel, { exact: false }),
      {
        target: { value: "A long-named synthetic desk lamp for shop visit tests." },
      },
    );
    fireEvent.change(
      screen.getByLabelText(vendorMessages.listings.fields.priceLabel, { exact: false }),
      { target: { value: "45" } },
    );
    fireEvent.click(
      screen.getByRole("button", { name: vendorMessages.listings.quickList.saveDraft }),
    );
    await waitFor(() => expect(onSuccess).toHaveBeenCalled());
    expect(client.createListing).toHaveBeenCalledWith(
      expect.objectContaining({ title_override: longTitle }),
    );
    expect(titleInput.value).toBe(`  ${longTitle}  `);
  });
});
