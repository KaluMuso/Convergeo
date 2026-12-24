// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import catalogMessages from "../../../../../../../packages/i18n/messages/en/catalog.json";

const cartMocks = vi.hoisted(() => ({
  addCartItem: vi.fn().mockResolvedValue({ items: [{ qty: 2 }] }),
  openMiniCart: vi.fn(),
  setLastAddedMessage: vi.fn(),
}));
vi.mock("../cart/mini-cart-drawer", () => cartMocks);
const { addCartItem, openMiniCart } = cartMocks;

vi.mock("next-intl", () => ({
  useTranslations: () => {
    const t = (key: string, values?: Record<string, number | string>) => {
      if (key === "pdp.buyBox.lowStock") {
        return `Only ${values?.count ?? 0} left`;
      }
      if (key === "pdp.buyBox.moq") {
        return `MOQ ${values?.count ?? 0}`;
      }
      if (key === "pdp.leadTime") {
        return `Requires ${values?.days ?? 0} days lead time`;
      }
      if (key === "pdp.value.totalPay.codUpTo") {
        return `or cash up to ${values?.cap ?? ""}`;
      }
      if (key === "pdp.buyBox.pickup.required") {
        return "Select a pickup branch to add this item";
      }
      return key;
    };
    t.raw = (key: string) => (key === "pdp.trust.seller" ? "Sold by {name}" : key);
    return t;
  },
}));

// Default: not branch-tracked, so existing (pre-pickup-flow) tests keep
// their original add-to-cart behavior unchanged. Pickup-specific tests
// below override this per-case.
const usePickupLocationSelectionMock = vi.fn((_listingId: string | null) => ({
  branchTracked: false as boolean | null,
  locations: [] as Array<{
    id: string;
    landmark: string;
    lat: number;
    lng: number;
  }>,
  loading: false,
  loadError: false,
  selectedLocationId: null as string | null,
  selectLocation: vi.fn(),
}));

vi.mock("./use-pickup-location-selection", () => ({
  usePickupLocationSelection: (listingId: string | null) =>
    usePickupLocationSelectionMock(listingId),
}));

import {
  BuyBox,
  clampQuantity,
  getMaxQuantity,
  getStockLabel,
  type BuyBoxLabels,
  type BuyBoxListing,
} from "./buy-box";
import { useListingPurchase } from "./use-listing-purchase";

import type { PickupLocationPickerLabels } from "./pickup-location-picker";

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.doMock("../cart/mini-cart-drawer", () => cartMocks);
  cartMocks.addCartItem.mockReset().mockResolvedValue({ items: [{ qty: 2 }] });
  usePickupLocationSelectionMock.mockReturnValue({
    branchTracked: false,
    locations: [],
    loading: false,
    loadError: false,
    selectedLocationId: null,
    selectLocation: vi.fn(),
  });
});

const labels: BuyBoxLabels = {
  priceLabel: "Price",
  quantityLabel: "Quantity",
  buyBoxAriaLabel: "Purchase options",
  decreaseLabel: "Decrease",
  increaseLabel: "Increase",
  decreaseSymbol: "-",
  increaseSymbol: "+",
  addToCartLabel: "Add to cart",
  addingToCartLabel: "Adding…",
  addToCartErrorLabel: "Could not add to cart. Try again.",
  inStockLabel: "In stock",
  outOfStockLabel: "Out of stock",
  alwaysAvailableLabel: "Available",
  singleVendorLabel: "Single vendor",
  conditionNewLabel: "New",
  conditionRefurbishedLabel: "Refurbished",
  conditionUsedLabel: "Used",
  conditionAuthenticityLabel: "Condition & Authenticity",
};

const pickupLabels: PickupLocationPickerLabels = {
  heading: "Choose a pickup branch",
  selectAria: "Pickup branch",
  placeholder: "Select a branch",
  loading: "Loading pickup branches…",
  loadError: "Could not load pickup branches. Try again.",
  unavailable: "No pickup branch is currently available for this item",
};

const inStockListing: BuyBoxListing = {
  id: "listing-1",
  title: "Phone",
  priceNgwee: 450_000,
  condition: "new",
  stockMode: "tracked",
  stockQty: 5,
  moq: 1,
  inStock: true,
};

const outOfStockListing: BuyBoxListing = {
  ...inStockListing,
  stockQty: 0,
  inStock: false,
};

describe("buy-box helpers", () => {
  it("clamps quantity to stock", () => {
    expect(clampQuantity(10, inStockListing)).toBe(5);
    expect(clampQuantity(0, inStockListing)).toBe(1);
  });

  it("reports stock labels", () => {
    const withLowStock = {
      ...labels,
      lowStockLabel: (count: number) => `Only ${count} left`,
    };
    expect(getStockLabel({ ...inStockListing, lowStockThreshold: 5 }, withLowStock)).toBe(
      "Only 5 left",
    );
    // Threshold is API-driven: 3 units is not "low" under a threshold of 2...
    expect(
      getStockLabel({ ...inStockListing, stockQty: 3, lowStockThreshold: 2 }, withLowStock),
    ).toBe("In stock");
    // ...and with no threshold available we never invent a low-stock claim.
    expect(getStockLabel(inStockListing, withLowStock)).toBe("In stock");
    expect(getStockLabel({ ...inStockListing, lowStockThreshold: null }, withLowStock)).toBe(
      "In stock",
    );
    expect(getStockLabel(outOfStockListing, withLowStock)).toBe("Out of stock");
    expect(
      getStockLabel(
        { ...inStockListing, stockMode: "always_available", stockQty: null },
        withLowStock,
      ),
    ).toBe("Available");
  });

  it("caps max quantity for tracked stock", () => {
    expect(getMaxQuantity(inStockListing)).toBe(5);
    expect(getMaxQuantity(outOfStockListing)).toBe(1);
  });

  it("uses weekly capacity for made-to-order listings", () => {
    const mtoListing: BuyBoxListing = {
      ...inStockListing,
      productClass: "E",
      stockQty: 0,
      leadTimeDays: 14,
      vendorCapacityPerWeek: 3,
    };
    expect(getMaxQuantity(mtoListing)).toBe(3);
  });
});

describe("BuyBox — quantity tier price", () => {
  const tiered: BuyBoxListing = {
    ...inStockListing,
    priceNgwee: 50_000,
    moq: 10,
    stockQty: 500,
    priceTiers: [
      { minQty: 5, priceNgwee: 48_000 },
      { minQty: 12, priceNgwee: 45_000 },
    ],
  };

  it("shows the tier price for the starting quantity and follows the stepper", async () => {
    const user = userEvent.setup();
    render(
      <BuyBox listing={tiered} labels={labels} pickupLabels={pickupLabels} singleVendor={false} />,
    );
    // MOQ 10 already qualifies for the 5+ tier.
    expect(screen.getByTestId("pdp-price")).toHaveTextContent("K480.00");
    await user.click(screen.getByTestId("pdp-qty-increase"));
    await user.click(screen.getByTestId("pdp-qty-increase"));
    expect(screen.getByTestId("pdp-qty-value")).toHaveTextContent("12");
    expect(screen.getByTestId("pdp-price")).toHaveTextContent("K450.00");
    expect(screen.getByTestId("pdp-total-pay-breakdown")).toHaveTextContent("K5,400.00");
  });
});

describe("BuyBox — wholesale quantities above the retail cap", () => {
  it("starts at an MOQ above 99 and can reach higher tiers", () => {
    const listing: BuyBoxListing = {
      ...inStockListing,
      stockMode: "always_available",
      stockQty: null,
      moq: 100,
      priceTiers: [{ minQty: 250, priceNgwee: 400_000 }],
    };
    expect(clampQuantity(100, listing)).toBe(100);
    expect(getMaxQuantity(listing)).toBe(250);
    expect(getMaxQuantity({ ...listing, priceTiers: undefined })).toBe(100);
    expect(getMaxQuantity({ ...inStockListing, stockMode: "always_available" })).toBe(99);
  });
});

describe("BuyBox", () => {
  it("renders in-stock state with working stepper", async () => {
    const user = userEvent.setup();
    render(
      <BuyBox
        listing={{ ...inStockListing, lowStockThreshold: 5 }}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
      />,
    );

    expect(screen.getByTestId("pdp-stock-state")).toHaveTextContent("Only 5 left");
    expect(screen.getByTestId("pdp-price")).toHaveTextContent("K4,500.00");
    expect(screen.getByTestId("pdp-add-to-cart")).toBeEnabled();

    await user.click(screen.getByTestId("pdp-qty-increase"));
    expect(screen.getByTestId("pdp-qty-value")).toHaveTextContent("2");
  });

  it("adds to cart from the buy box (not branch-tracked — no location needed)", async () => {
    const user = userEvent.setup();
    render(
      <BuyBox
        listing={inStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
      />,
    );

    await user.click(screen.getByTestId("pdp-add-to-cart"));

    await waitFor(() => {
      expect(addCartItem).toHaveBeenCalledWith("listing-1", 1, undefined, undefined);
      expect(openMiniCart).toHaveBeenCalled();
      expect(screen.getByTestId("pdp-add-to-cart-success")).toHaveTextContent("Add to cart");
    });
  });

  it("hides the cash line until cash is on and the real limit is known", () => {
    const affordable = { ...inStockListing, priceNgwee: 20_000 };
    const { unmount } = render(
      <BuyBox listing={affordable} labels={labels} pickupLabels={pickupLabels} singleVendor />,
    );
    expect(screen.getByTestId("pdp-payment-methods")).not.toHaveTextContent("cash up to");
    unmount();
    const { unmount: unmount2 } = render(
      <BuyBox
        listing={affordable}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor
        showCashOnDelivery
      />,
    );
    // Cash on but the limit is unknown: nothing invented, line stays hidden.
    expect(screen.getByTestId("pdp-payment-methods")).not.toHaveTextContent("cash up to");
    unmount2();
    render(
      <BuyBox
        listing={affordable}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor
        showCashOnDelivery
        codCapNgwee={50_000}
      />,
    );
    expect(screen.getByTestId("pdp-payment-methods")).toHaveTextContent(
      /^.*or cash up to K500(?!\.)/,
    );
  });

  it("shows the configured cash limit and hides it above the limit", () => {
    const { unmount } = render(
      <BuyBox
        listing={{ ...inStockListing, priceNgwee: 20_000 }}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor
        showCashOnDelivery
        codCapNgwee={30_000}
      />,
    );
    expect(screen.getByTestId("pdp-payment-methods")).toHaveTextContent(/or cash up to K300(?!\.)/);
    unmount();
    render(
      <BuyBox
        listing={{ ...inStockListing, priceNgwee: 40_000 }}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor
        showCashOnDelivery
        codCapNgwee={30_000}
      />,
    );
    expect(screen.getByTestId("pdp-payment-methods")).not.toHaveTextContent("cash up to");
  });

  it("replaces the stepper and Add to cart with Notify me when out of stock", async () => {
    render(
      <BuyBox
        listing={outOfStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor
      />,
    );

    expect(screen.getByTestId("pdp-stock-state")).toHaveTextContent("Out of stock");
    // The state sits beside the price, and no delivery/total estimate is shown.
    expect(screen.getByTestId("pdp-stock-state").parentElement).toBe(
      screen.getByTestId("price-block")?.parentElement ?? null,
    );
    expect(screen.queryByTestId("pdp-total-pay-breakdown")).not.toBeInTheDocument();
    expect(screen.queryByTestId("pdp-payment-methods")).not.toBeInTheDocument();
    expect(screen.queryByTestId("pdp-qty-decrease")).not.toBeInTheDocument();
    expect(screen.queryByTestId("pdp-add-to-cart")).not.toBeInTheDocument();
    // Lazy chunk (next/dynamic) — wait for it.
    expect(await screen.findByTestId("pdp-notify-me", {}, { timeout: 5000 })).toBeInTheDocument();
    // No related rail on the page: "See similar items" must not be offered.
    expect(
      screen.getByTestId("pdp-out-of-stock").querySelector('a[href="#pdp-related"]'),
    ).toBeNull();
    expect(screen.getByTestId("pdp-single-vendor")).toBeInTheDocument();
  });

  it("offers See similar items once the related rail has rendered", async () => {
    document.body.insertAdjacentHTML(
      "beforeend",
      '<div id="pdp-related"><section data-testid="pdp-related"></section></div>',
    );
    render(
      <BuyBox
        listing={outOfStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor
      />,
    );
    await waitFor(
      () => {
        expect(document.querySelector('a[href="#pdp-related"]')).not.toBeNull();
      },
      { timeout: 8000 },
    );
    document.getElementById("pdp-related")?.remove();
  }, 15_000);

  it("surfaces preferred seller at the purchase moment", () => {
    render(
      <BuyBox
        listing={inStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
        seller={{
          displayName: "Lusaka Hub",
          ratingLabel: "4.8 (12)",
          preferred: true,
        }}
        preferredBadgeLabel="Preferred seller"
      />,
    );

    expect(screen.getByTestId("pdp-buy-box-seller")).toHaveTextContent("Sold by Lusaka Hub");
    expect(screen.getByTestId("corner-ribbon-trust")).toHaveTextContent("Preferred seller");
  });

  it("links the seller name to the shop when a vendor slug exists", () => {
    render(
      <BuyBox
        listing={inStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
        seller={{
          displayName: "Lusaka Hub",
          vendorSlug: "lusaka-hub",
          ratingLabel: null,
          preferred: false,
        }}
      />,
    );

    expect(screen.getByTestId("pdp-buy-box-seller")).toHaveTextContent("Sold by Lusaka Hub");
    expect(screen.getByTestId("pdp-buy-box-seller-link")).toHaveAttribute(
      "href",
      expect.stringContaining("lusaka-hub"),
    );
  });
});

describe("BuyBox — required pickup branch selection", () => {
  it("disables Add to Cart while branch-tracking status is unknown (loading)", () => {
    usePickupLocationSelectionMock.mockReturnValue({
      branchTracked: null,
      locations: [],
      loading: true,
      loadError: false,
      selectedLocationId: null,
      selectLocation: vi.fn(),
    });
    render(
      <BuyBox
        listing={inStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
      />,
    );

    expect(screen.getByTestId("pdp-pickup-location-loading")).toBeInTheDocument();
    expect(screen.getByTestId("pdp-add-to-cart")).toBeDisabled();
  });

  it("shows an honest unavailable state and keeps Add to Cart disabled when branch-tracked with zero active branches", () => {
    usePickupLocationSelectionMock.mockReturnValue({
      branchTracked: true,
      locations: [],
      loading: false,
      loadError: false,
      selectedLocationId: null,
      selectLocation: vi.fn(),
    });
    render(
      <BuyBox
        listing={inStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
      />,
    );

    expect(screen.getByTestId("pdp-pickup-location-unavailable")).toBeInTheDocument();
    expect(screen.getByTestId("pdp-add-to-cart")).toBeDisabled();
  });

  it("requires an explicit branch selection — never auto-selects — before Add to Cart is enabled", async () => {
    const selectLocation = vi.fn();
    usePickupLocationSelectionMock.mockReturnValue({
      branchTracked: true,
      locations: [
        { id: "branch-1", landmark: "East Park Mall", lat: -15.4, lng: 28.3 },
        { id: "branch-2", landmark: "Manda Hill", lat: -15.41, lng: 28.31 },
      ],
      loading: false,
      loadError: false,
      selectedLocationId: null,
      selectLocation,
    });
    render(
      <BuyBox
        listing={inStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
      />,
    );

    const select = screen.getByTestId("pdp-pickup-location-select");
    expect(select).toBeInTheDocument();
    expect(screen.getByTestId("pdp-add-to-cart")).toBeDisabled();

    const user = userEvent.setup();
    await user.selectOptions(select, "branch-2");
    expect(selectLocation).toHaveBeenCalledWith("branch-2");
    // The mock hook doesn't re-render with the new selection itself (that's
    // the real hook's job) — this proves the picker calls through with the
    // exact chosen id, never guessing/defaulting one.
  });

  it("sends the selected pickup_location_id and fulfilment=pickup through addCartItem", async () => {
    usePickupLocationSelectionMock.mockReturnValue({
      branchTracked: true,
      locations: [{ id: "branch-1", landmark: "East Park Mall", lat: -15.4, lng: 28.3 }],
      loading: false,
      loadError: false,
      selectedLocationId: "branch-1",
      selectLocation: vi.fn(),
    });
    const user = userEvent.setup();
    render(
      <BuyBox
        listing={inStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
      />,
    );

    expect(screen.getByTestId("pdp-add-to-cart")).toBeEnabled();
    await user.click(screen.getByTestId("pdp-add-to-cart"));

    await waitFor(() => {
      expect(addCartItem).toHaveBeenCalledWith("listing-1", 1, undefined, {
        pickupLocationId: "branch-1",
        fulfilment: "pickup",
      });
    });
  });

  it("blocks the click-time fallback with a real error if somehow clicked without a selection", async () => {
    usePickupLocationSelectionMock.mockReturnValue({
      branchTracked: true,
      locations: [{ id: "branch-1", landmark: "East Park Mall", lat: -15.4, lng: 28.3 }],
      loading: false,
      loadError: false,
      selectedLocationId: null,
      selectLocation: vi.fn(),
    });
    render(
      <BuyBox
        listing={inStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
      />,
    );

    // The button is disabled in this state (proven above); addCartItem must
    // never fire even if some future change bypasses the disabled attribute.
    expect(screen.getByTestId("pdp-add-to-cart")).toBeDisabled();
    expect(addCartItem).not.toHaveBeenCalled();
  });
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

describe("standalone purchase while cart actions load", () => {
  it("locks the first interaction before module loading and emits success only after the request", async () => {
    const module = deferred<typeof cartMocks>();
    const response = deferred<{ items: Array<{ qty: number }> }>();
    const load = vi.fn(() => module.promise);
    vi.doMock("../cart/mini-cart-drawer", load);
    cartMocks.addCartItem.mockReturnValueOnce(response.promise);
    const onAdded = vi.fn();
    render(
      <BuyBox
        listing={inStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
        onAddedToCart={onAdded}
      />,
    );
    const button = screen.getByTestId("pdp-add-to-cart");
    act(() => {
      fireEvent.click(button);
      fireEvent.click(button);
    });
    expect(button).toBeDisabled();
    await waitFor(() => expect(load).toHaveBeenCalledOnce());
    expect(addCartItem).not.toHaveBeenCalled();
    expect(onAdded).not.toHaveBeenCalled();
    await act(async () => {
      module.resolve(cartMocks);
    });
    await waitFor(() => expect(addCartItem).toHaveBeenCalledOnce());
    expect(addCartItem).toHaveBeenCalledWith("listing-1", 1, undefined, undefined);
    expect(openMiniCart).not.toHaveBeenCalled();
    expect(cartMocks.setLastAddedMessage).not.toHaveBeenCalled();
    expect(onAdded).not.toHaveBeenCalled();
    expect(button).toBeDisabled();
    await act(async () => {
      response.resolve({ items: [{ qty: 1 }] });
    });
    await waitFor(() => expect(onAdded).toHaveBeenCalledOnce());
    expect(openMiniCart).toHaveBeenCalledOnce();
    expect(cartMocks.setLastAddedMessage).toHaveBeenCalledExactlyOnceWith(labels.addToCartLabel);
    expect(button).toBeEnabled();
  });

  it("renders one localized shared-purchase error only after a delayed request rejects", async () => {
    const localizedLabels = {
      ...labels,
      addToCartErrorLabel: catalogMessages.pdp.buyBox.addToCartError,
    };
    expect(localizedLabels.addToCartErrorLabel).toEqual(expect.any(String));
    expect(localizedLabels.addToCartErrorLabel.trim()).not.toBe("");
    let reject!: (error: Error) => void;
    cartMocks.addCartItem.mockReturnValueOnce(
      new Promise((_resolve, fail) => {
        reject = fail;
      }),
    );
    function SharedPurchase() {
      const purchase = useListingPurchase(inStockListing, localizedLabels);
      return purchase ? (
        <BuyBox
          listing={inStockListing}
          labels={localizedLabels}
          pickupLabels={pickupLabels}
          singleVendor={false}
          purchase={purchase}
        />
      ) : null;
    }
    render(<SharedPurchase />);
    const button = screen.getByTestId("pdp-add-to-cart");
    await userEvent.click(button);
    await waitFor(() => expect(addCartItem).toHaveBeenCalledOnce());
    vi.useFakeTimers();
    try {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(6000);
      });
      expect(screen.queryAllByTestId("pdp-add-to-cart-error")).toHaveLength(0);
      expect(button).toBeDisabled();
      await act(async () => {
        reject(new Error("Synthetic connection reset after commit"));
      });
      const alerts = screen.getAllByTestId("pdp-add-to-cart-error");
      expect(alerts).toHaveLength(1);
      expect(alerts[0]).toBeVisible();
      expect(alerts[0]).toHaveAttribute("role", "alert");
      expect(alerts[0]).toHaveTextContent(localizedLabels.addToCartErrorLabel);
      expect(button).toBeEnabled();
      expect(screen.queryByTestId("pdp-add-to-cart-success")).not.toBeInTheDocument();
      expect(openMiniCart).not.toHaveBeenCalled();
      expect(cartMocks.setLastAddedMessage).not.toHaveBeenCalled();
      expect(addCartItem).toHaveBeenCalledOnce();
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows existing errors on import and request failure, then permits a successful retry", async () => {
    vi.doMock("../cart/mini-cart-drawer", () => {
      throw new Error("Chunk unavailable");
    });
    const onAdded = vi.fn();
    render(
      <BuyBox
        listing={inStockListing}
        labels={labels}
        pickupLabels={pickupLabels}
        singleVendor={false}
        onAddedToCart={onAdded}
      />,
    );
    const button = screen.getByTestId("pdp-add-to-cart");
    await userEvent.click(button);
    expect(await screen.findByText(labels.addToCartErrorLabel)).toBeInTheDocument();
    await waitFor(() => expect(button).toBeEnabled());
    expect(addCartItem).not.toHaveBeenCalled();
    expect(onAdded).not.toHaveBeenCalled();
    vi.doMock("../cart/mini-cart-drawer", () => cartMocks);
    cartMocks.addCartItem.mockRejectedValueOnce(new Error("Request unavailable"));
    await userEvent.click(button);
    await waitFor(() => expect(addCartItem).toHaveBeenCalledOnce());
    await waitFor(() => expect(button).toBeEnabled());
    expect(screen.getByText(labels.addToCartErrorLabel)).toBeInTheDocument();
    expect(onAdded).not.toHaveBeenCalled();
    expect(openMiniCart).not.toHaveBeenCalled();
    await userEvent.click(button);
    await waitFor(() => expect(onAdded).toHaveBeenCalledOnce());
    expect(addCartItem).toHaveBeenCalledTimes(2);
    expect(openMiniCart).toHaveBeenCalledOnce();
    expect(screen.queryByText(labels.addToCartErrorLabel)).not.toBeInTheDocument();
  });
});
