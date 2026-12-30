// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import en from "../../../../../../../packages/i18n/messages/en/vendor.json";

const makeClient = () => ({
  suggestProducts: vi.fn(),
  listCategories: vi.fn(),
  getCanonicalPreview: vi.fn(),
  createListing: vi.fn(),
});

describe("AttachForm publish guard", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("sends only one create request when Publish is double-tapped", async () => {
    const client = makeClient();
    let releaseCreate: (() => void) | undefined;
    const createStarted = new Promise<void>((resolve) => {
      releaseCreate = resolve;
    });
    client.getCanonicalPreview.mockResolvedValue({
      product_id: "cat-prod-8821",
      name: "Field bracket sample",
      brand: null,
      spec: {},
      category_id: "cat-1",
      category_name: "Hardware",
      commission: { rate_bps: 500, label: "5%" },
      product_class: "A",
    });
    client.createListing.mockImplementation(
      () =>
        new Promise((resolve) => {
          createStarted.then(() =>
            resolve({
              listing_id: "list-8821",
              requires_evidence: false,
            }),
          );
        }),
    );

    const { AttachForm } = await import("./attach-form");
    render(
      createElement(AttachForm, {
        client,
        productId: "cat-prod-8821",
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
          commission: {
            heading: "Commission",
            body: "{rate}",
            rate: "5%",
          } as never,
          submitError: "Submit failed",
          standaloneRequired: "Standalone only",
        },
      }),
    );

    await waitFor(() => expect(screen.getByText("Field bracket sample")).toBeInTheDocument());

    const price = screen.getByLabelText(en.listings.fields.priceLabel);
    fireEvent.change(price, { target: { value: "24.50" } });
    fireEvent.change(screen.getByLabelText(en.listings.fields.stockQtyLabel), {
      target: { value: "4" },
    });

    const publish = screen.getByRole("button", { name: "Publish listing" });
    fireEvent.click(publish);
    fireEvent.click(publish);

    await waitFor(() => expect(client.createListing).toHaveBeenCalledTimes(1));
    releaseCreate?.();
    await waitFor(() => expect(client.createListing).toHaveBeenCalledTimes(1));
  });
});
