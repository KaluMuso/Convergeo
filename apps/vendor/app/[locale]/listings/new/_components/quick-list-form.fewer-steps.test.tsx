// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../../packages/i18n/messages/en/vendor.json";

import { QuickListForm } from "./quick-list-form";

import type { CategoryOption, ListingCreateResponse } from "../_lib/types";

const category: CategoryOption = {
  id: "10000000-0000-0000-0000-000000000001",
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

function fieldLabels() {
  return {
    ...vendorMessages.listings.fields,
    required: vendorMessages.listings.errors.required,
    evidenceDraftNotice: vendorMessages.listings.quickList.draftNotice,
    saveDraft: vendorMessages.listings.quickList.saveDraft,
    savingDraft: vendorMessages.listings.quickList.savingDraft,
  };
}

function mount() {
  const client = makeClient();
  const onError = vi.fn();
  render(
    createElement(QuickListForm, {
      client,
      wholesaleEnabled: false,
      showProductClassSelect: false,
      commissionOverride: { loadState: "ready", active: null },
      locale: "en",
      onSuccess: vi.fn(),
      onError,
      onRequestCatalog: vi.fn(),
      labels: {
        ...vendorMessages.listings.quickList,
        categoryLabel: vendorMessages.listings.newCanonical.categoryLabel,
        categoryPlaceholder: vendorMessages.listings.newCanonical.categoryPlaceholder,
        catalogLabel: vendorMessages.listings.tabs.attach,
        fields: fieldLabels(),
        submitError: vendorMessages.listings.errors.submitFailed,
        standaloneRequired: vendorMessages.listings.errors.standalone_required,
        required: vendorMessages.listings.errors.required,
        moreDetails: vendorMessages.listings.quickList.moreDetails,
        commission: vendorMessages.listings.commission,
      },
    }),
  );
  return { client, onError };
}

function input(label: string) {
  return screen.getByLabelText(label, { exact: false });
}

afterEach(() => {
  cleanup();
});

describe("QuickList fewer-steps layout", () => {
  it("keeps More details collapsed until the vendor opens it", async () => {
    mount();
    await waitFor(() => expect(screen.getByTestId("listing-more-details")).toBeInTheDocument());
    expect(screen.getByTestId("listing-more-details")).not.toHaveAttribute("open");
    const condition = screen.queryByLabelText(vendorMessages.listings.fields.conditionLabel, {
      exact: false,
    });
    expect(condition?.closest("details")).toBe(screen.getByTestId("listing-more-details"));
  });

  it("still validates required title, category, description and price", async () => {
    const { client, onError } = mount();
    await waitFor(() => expect(client.listCategories).toHaveBeenCalled());

    fireEvent.click(
      screen.getByRole("button", {
        name: vendorMessages.listings.quickList.saveDraft,
      }),
    );

    await waitFor(() => expect(onError).toHaveBeenCalled());
    expect(client.createListing).not.toHaveBeenCalled();
    expect(screen.getAllByText(vendorMessages.listings.errors.required).length).toBeGreaterThan(0);
    expect(
      screen.getByText(vendorMessages.listings.quickList.descriptionInvalid),
    ).toBeInTheDocument();
    expect(screen.getByText(vendorMessages.listings.fields.priceInvalid)).toBeInTheDocument();
  });

  it("keeps More details closed when only the price field fails validation", async () => {
    const { client, onError } = mount();
    await waitFor(() => expect(client.listCategories).toHaveBeenCalled());

    fireEvent.change(input(vendorMessages.listings.quickList.titleLabel), {
      target: { value: "Used chair" },
    });
    fireEvent.change(input(vendorMessages.listings.newCanonical.categoryLabel), {
      target: { value: category.id },
    });
    fireEvent.change(input(vendorMessages.listings.quickList.descriptionLabel), {
      target: {
        value: "A sturdy wooden chair with armrests and a woven seat.",
      },
    });

    fireEvent.click(
      screen.getByRole("button", {
        name: vendorMessages.listings.quickList.saveDraft,
      }),
    );

    await waitFor(() => expect(onError).toHaveBeenCalled());
    expect(client.createListing).not.toHaveBeenCalled();
    expect(screen.getByText(vendorMessages.listings.fields.priceInvalid)).toBeInTheDocument();
    expect(screen.getByTestId("listing-more-details")).not.toHaveAttribute("open");
  });

  it("submits a minimal valid draft without opening More details", async () => {
    const { client } = mount();
    const response: ListingCreateResponse = {
      listing_id: "40000000-0000-0000-0000-000000000001",
      mode: "quick_list",
      status: "draft",
      product_id: null,
      product_status: null,
      commission: null,
      requires_evidence: false,
    };
    client.createListing.mockResolvedValue(response);
    const onSuccess = vi.fn();

    cleanup();
    render(
      createElement(QuickListForm, {
        client,
        wholesaleEnabled: false,
        showProductClassSelect: false,
        commissionOverride: { loadState: "ready", active: null },
        locale: "en",
        onSuccess,
        onError: vi.fn(),
        onRequestCatalog: vi.fn(),
        labels: {
          ...vendorMessages.listings.quickList,
          categoryLabel: vendorMessages.listings.newCanonical.categoryLabel,
          categoryPlaceholder: vendorMessages.listings.newCanonical.categoryPlaceholder,
          catalogLabel: vendorMessages.listings.tabs.attach,
          fields: fieldLabels(),
          submitError: vendorMessages.listings.errors.submitFailed,
          standaloneRequired: vendorMessages.listings.errors.standalone_required,
          required: vendorMessages.listings.errors.required,
          moreDetails: vendorMessages.listings.quickList.moreDetails,
          commission: vendorMessages.listings.commission,
        },
      }),
    );

    await waitFor(() => expect(client.listCategories).toHaveBeenCalled());

    fireEvent.change(input(vendorMessages.listings.quickList.titleLabel), {
      target: { value: "Used chair" },
    });
    fireEvent.change(input(vendorMessages.listings.newCanonical.categoryLabel), {
      target: { value: category.id },
    });
    fireEvent.change(input(vendorMessages.listings.quickList.descriptionLabel), {
      target: {
        value: "A sturdy wooden chair with armrests and a woven seat.",
      },
    });
    fireEvent.change(input(vendorMessages.listings.fields.priceLabel), {
      target: { value: "150" },
    });

    fireEvent.click(
      screen.getByRole("button", {
        name: vendorMessages.listings.quickList.saveDraft,
      }),
    );

    await waitFor(() => expect(onSuccess).toHaveBeenCalledWith(response, false));
    expect(client.createListing).toHaveBeenCalledOnce();
  });
});
