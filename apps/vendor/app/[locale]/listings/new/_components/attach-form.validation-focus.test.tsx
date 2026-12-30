// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import en from "../../../../../../../packages/i18n/messages/en/vendor.json";
import { listingFieldDomId } from "../_lib/listing-form-focus";

const makeClient = () => ({
  suggestProducts: vi.fn(),
  listCategories: vi.fn(),
  getCanonicalPreview: vi.fn(),
  createListing: vi.fn(),
});

describe("AttachForm validation focus", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("focuses the price field and links it to the error after an empty submit", async () => {
    const client = makeClient();
    client.getCanonicalPreview.mockResolvedValue({
      product_id: "cat-prod-4410",
      name: "Lintel beam",
      brand: null,
      spec: {},
      category_id: "cat-1",
      category_name: "Build",
      commission: { rate_bps: 500, label: "5%" },
      product_class: "A",
    });

    const { AttachForm } = await import("./attach-form");
    render(
      createElement(AttachForm, {
        client,
        productId: "cat-prod-4410",
        wholesaleEnabled: false,
        showProductClassSelect: false,
        onSuccess: vi.fn(),
        onError: vi.fn(),
        labels: {
          specHeading: "Specs",
          publish: "Publish listing",
          publishing: "Publishing",
          fields: {
            ...en.listings.fields,
            required: en.listings.errors.required,
            saveDraft: en.listings.quickList.saveDraft,
            savingDraft: en.listings.quickList.savingDraft,
            evidenceDraftNotice: en.listings.quickList.draftNotice,
          },
          commission: { heading: "c", body: "{rate}", rate: "5%" } as never,
          submitError: "Submit failed",
          standaloneRequired: "Standalone only",
          publishBlocked: "Complete required fields",
        },
      }),
    );

    await waitFor(() => expect(screen.getByText("Lintel beam")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Publish listing" }));

    const priceId = listingFieldDomId("price_ngwee");
    await waitFor(() => {
      const price = document.getElementById(priceId) as HTMLInputElement | null;
      expect(price).not.toBeNull();
      expect(document.activeElement).toBe(price);
      expect(price).toHaveAttribute("aria-invalid", "true");
    });
    expect(screen.getByRole("alert")).toHaveTextContent(en.listings.fields.priceInvalid);
    expect(client.createListing).not.toHaveBeenCalled();
  });
});
