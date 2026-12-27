import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, unknown>) =>
    values ? `${key} ${JSON.stringify(values)}` : key,
}));

import { VariantsEditor } from "./variants-editor";

import type { ListingVariantsResponse } from "../[id]/edit/_lib/manage-client";

afterEach(() => cleanup());

const existing: ListingVariantsResponse = {
  listing_id: "listing-1",
  listing_price_ngwee: 20_000,
  stock_mode: "tracked",
  groups: [
    {
      id: "g1",
      name: "Colour",
      display: "swatch",
      values: [
        { id: "v1", label: "Red", swatch_hex: "#C0392B" },
        { id: "v2", label: "Blue", swatch_hex: null },
      ],
    },
  ],
  variants: [
    {
      id: "x1",
      options: ["Red"],
      sku: "R",
      stock_qty: 4,
      price_ngwee: 25_000,
      compare_at_ngwee: null,
      image_public_id: null,
      status: "active",
    },
  ],
};

function client(response: ListingVariantsResponse = existing) {
  return {
    getVariants: vi.fn().mockResolvedValue(response),
    replaceVariants: vi.fn().mockResolvedValue(response),
  };
}

function renderEditor(api = client()) {
  render(
    <VariantsEditor
      listingId="listing-1"
      client={api}
      imagePublicIds={["img/1"]}
      stockTracked
      listingPriceNgwee={20_000}
    />,
  );
  return api;
}

describe("VariantsEditor", () => {
  it("loads existing options into the matrix with kwacha prices", async () => {
    renderEditor();
    expect(await screen.findByTestId("variants-matrix")).toBeInTheDocument();
    expect(screen.getByTestId("variants-row-0")).toHaveTextContent("Red");
    expect(screen.getByDisplayValue("250.00")).toBeInTheDocument();
    expect(screen.getByTestId("variants-row-1")).toHaveTextContent("Blue");
  });

  it("blocks saving and points at the field when stock is missing", async () => {
    const api = renderEditor();
    await screen.findByTestId("variants-matrix");
    fireEvent.click(screen.getByTestId("variants-save"));
    expect(api.replaceVariants).not.toHaveBeenCalled();
    expect(screen.getByTestId("variants-status")).toHaveTextContent("listings.variants.fixErrors");
    expect(screen.getByText(/listings\.variants\.errors\.stockRequired/)).toBeInTheDocument();
  });

  it("does not reload options when the API client identity changes", async () => {
    const api = client();
    const view = render(
      <VariantsEditor
        listingId="listing-1"
        client={api}
        imagePublicIds={["img/1"]}
        stockTracked
        listingPriceNgwee={20_000}
      />,
    );
    await screen.findByTestId("variants-matrix");
    fireEvent.click(screen.getByTestId("variants-add-group"));
    fireEvent.change(screen.getByTestId("variants-group-name-1"), {
      target: { value: "Size" },
    });
    fireEvent.change(screen.getByTestId("variants-value-1-0"), {
      target: { value: "M" },
    });
    expect(api.getVariants).toHaveBeenCalledTimes(1);
    const nextClient = {
      getVariants: vi.fn().mockResolvedValue(existing),
      replaceVariants: api.replaceVariants,
    };
    view.rerender(
      <VariantsEditor
        listingId="listing-1"
        client={nextClient}
        imagePublicIds={["img/1"]}
        stockTracked
        listingPriceNgwee={20_000}
      />,
    );
    await waitFor(() => expect(nextClient.getVariants).not.toHaveBeenCalled());
    expect(screen.getByTestId("variants-group-name-1")).toHaveValue("Size");
  });

  it("adds a Size option, keeps the draft across re-renders and saves the new matrix", async () => {
    const api = renderEditor();
    await screen.findByTestId("variants-matrix");
    fireEvent.click(screen.getByTestId("variants-add-group"));
    fireEvent.change(screen.getByTestId("variants-group-name-1"), {
      target: { value: "Size" },
    });
    fireEvent.change(screen.getByTestId("variants-value-1-0"), {
      target: { value: "M" },
    });
    await waitFor(() => expect(screen.getByTestId("variants-row-1")).toHaveTextContent("Blue / M"));
    fireEvent.change(screen.getByTestId("variants-stock-0"), {
      target: { value: "3" },
    });
    fireEvent.change(screen.getByTestId("variants-stock-1"), {
      target: { value: "5" },
    });
    fireEvent.click(screen.getByTestId("variants-save"));

    await waitFor(() => expect(api.replaceVariants).toHaveBeenCalledTimes(1));
    const [, payload] = api.replaceVariants.mock.calls[0] as [
      string,
      ReturnType<typeof JSON.parse>,
    ];
    expect(payload.groups.map((g: { name: string }) => g.name)).toEqual(["Colour", "Size"]);
    // A new combination starts without a price override (inherits the listing price).
    expect(payload.variants[0]).toMatchObject({
      options: ["Red", "M"],
      stock_qty: 3,
      price_ngwee: null,
    });
    expect(payload.variants[1]).toMatchObject({
      options: ["Blue", "M"],
      price_ngwee: null,
    });
  });

  it("surfaces variants.invalid reasons with a specific message", async () => {
    const api = {
      getVariants: vi.fn().mockResolvedValue(existing),
      replaceVariants: vi.fn().mockRejectedValue(
        new ApiError("variants.invalid", "Variant options are invalid", {
          status: 422,
          details: { field: "variants", reason: "duplicateCombination" },
        }),
      ),
    };
    renderEditor(api);
    await screen.findByTestId("variants-matrix");
    fireEvent.change(screen.getByTestId("variants-stock-0"), {
      target: { value: "2" },
    });
    fireEvent.change(screen.getByTestId("variants-stock-1"), {
      target: { value: "3" },
    });
    fireEvent.click(screen.getByTestId("variants-save"));
    await waitFor(() =>
      expect(screen.getByTestId("variants-status")).toHaveTextContent(
        "listings.variants.errors.duplicateCombination",
      ),
    );
  });

  it("surfaces API validation field errors without wiping the draft", async () => {
    const api = {
      getVariants: vi.fn().mockResolvedValue(existing),
      replaceVariants: vi.fn().mockRejectedValue(
        new ApiError("validation_error", "Request validation failed", {
          status: 422,
          details: {
            fields: [
              {
                field: "variants.0.price_ngwee",
                message: "ngwee must be an integer, floats are forbidden",
              },
            ],
          },
        }),
      ),
    };
    renderEditor(api);
    await screen.findByTestId("variants-matrix");
    fireEvent.change(screen.getByTestId("variants-stock-0"), {
      target: { value: "2" },
    });
    fireEvent.change(screen.getByTestId("variants-stock-1"), {
      target: { value: "3" },
    });
    fireEvent.click(screen.getByTestId("variants-save"));
    await waitFor(() =>
      expect(screen.getByTestId("variants-status")).toHaveTextContent(
        "ngwee must be an integer, floats are forbidden",
      ),
    );
    expect(screen.getByText(/listings\.variants\.errors\.invalidPrice/)).toBeInTheDocument();
  });

  it("explains why a listing kind cannot have options", () => {
    render(
      <VariantsEditor
        listingId="listing-1"
        client={client()}
        imagePublicIds={[]}
        stockTracked
        listingPriceNgwee={20_000}
        unsupportedReason="wholesale"
      />,
    );
    expect(screen.getByRole("note")).toHaveTextContent("listings.variants.unsupported.wholesale");
  });

  it("never offers Save after the options failed to load, so a save cannot wipe the real sizes", async () => {
    const api = client();
    api.getVariants.mockRejectedValueOnce(new ApiError("network_error", "down", { status: 0 }));
    renderEditor(api);
    expect(await screen.findByTestId("variants-load-failed")).toBeInTheDocument();
    expect(screen.queryByTestId("variants-save")).not.toBeInTheDocument();
    expect(api.replaceVariants).not.toHaveBeenCalled();
  });

  it("loads the real options when the shop taps Try again after a failed load", async () => {
    const api = client();
    api.getVariants.mockRejectedValueOnce(new ApiError("network_error", "down", { status: 0 }));
    renderEditor(api);
    fireEvent.click(await screen.findByTestId("variants-retry-load"));
    expect(await screen.findByTestId("variants-matrix")).toBeInTheDocument();
    expect(screen.getByTestId("variants-save")).toBeInTheDocument();
    expect(api.getVariants).toHaveBeenCalledTimes(2);
  });

  it("sends the stock each loaded row showed when the shop saves, so live stock is kept", async () => {
    const api = renderEditor(
      client({
        ...existing,
        variants: [
          ...existing.variants,
          {
            ...existing.variants[0]!,
            id: "x2",
            options: ["Blue"],
            sku: "B",
            stock_qty: 6,
          },
        ],
      }),
    );
    await screen.findByTestId("variants-matrix");
    fireEvent.click(screen.getByTestId("variants-save"));
    await waitFor(() => expect(api.replaceVariants).toHaveBeenCalledTimes(1));
    const payload = api.replaceVariants.mock.calls[0]![1] as {
      variants: Array<{ stock_qty: number | null; stock_qty_seen?: number }>;
    };
    expect(payload.variants[0]).toMatchObject({
      stock_qty: 4,
      stock_qty_seen: 4,
    });
  });
});
