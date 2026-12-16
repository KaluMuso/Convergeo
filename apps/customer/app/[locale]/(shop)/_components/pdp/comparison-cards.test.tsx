// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, number | string>) => {
    if (key === "comparison.distanceMeters") {
      return `${values?.value ?? 0} m`;
    }
    if (key === "comparison.distanceKilometers") {
      return `${values?.value ?? 0} km`;
    }
    return key;
  },
}));

import { Comparison, type ComparisonLabels, type ComparisonListing } from "./comparison";

afterEach(() => {
  cleanup();
});

const labels: ComparisonLabels = {
  heading: "Compare sellers",
  vendorCount: "{count} sellers",
  sortLabel: "Sort by",
  sortPrice: "Lowest price",
  sortTotal: "Lowest total",
  sortDistance: "Nearest",
  price: "Price",
  condition: "Condition",
  distance: "{distance} away",
  vendor: "Seller",
  fulfillment: "Options",
  delivery: "Delivery",
  pickup: "Pickup",
  selectListing: "Select",
  selectedListing: "Selected",
  preferredBadge: "Preferred seller",
  noReviews: "No reviews yet",
  rating: "{rating} ({count} reviews)",
  conditionNew: "New",
  conditionRefurbished: "Refurbished",
  conditionUsed: "Used",
  usingFallbackLocation: "Distances from Lusaka CBD.",
  lowestPriceBadge: "Lowest price",
  deliveryFeeFree: "Free delivery",
  deliveryFeePlus: "+{fee} delivery",
  chipCod: "Pay on delivery",
  chipEscrow: "Held by Convergeo",
  readyIn: "Ready in {days} days",
};

const logisticsPillLabels = {
  delivery: "Lusaka delivery",
  pickup: "Pickup available",
};

const listings: ComparisonListing[] = [
  {
    id: "a",
    priceNgwee: 100_000,
    condition: "new",
    vendor: {
      id: "v1",
      slug: "alpha",
      displayName: "Alpha Shop",
      preferredBadge: true,
      ratingAvg: 4.5,
      ratingCount: 12,
      lat: -15.4,
      lng: 28.3,
      landmark: null,
    },
    deliveryAvailable: true,
    pickupAvailable: false,
  },
  {
    id: "b",
    priceNgwee: 90_000,
    condition: "refurbished",
    vendor: {
      id: "v2",
      slug: "beta",
      displayName: "Beta Mart",
      preferredBadge: false,
      ratingAvg: null,
      ratingCount: 0,
      lat: null,
      lng: null,
      landmark: null,
    },
    deliveryAvailable: false,
    pickupAvailable: true,
  },
];

describe("Comparison mobile cards", () => {
  it("renders seller cards and selects an offer", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();

    render(
      <Comparison
        listings={listings}
        selectedListingId="a"
        labels={labels}
        logisticsPillLabels={logisticsPillLabels}
        onSelect={onSelect}
      />,
    );

    expect(screen.getByTestId("pdp-compare-cards")).toBeInTheDocument();
    expect(screen.getByTestId("comparison-card-a")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("comparison-card-b")).toHaveAttribute("aria-pressed", "false");

    await user.click(screen.getByTestId("comparison-card-b"));
    expect(onSelect).toHaveBeenCalledWith("b");
  });

  it("shows the Used condition label for used offers in multi-seller comparison", () => {
    const onSelect = vi.fn();
    render(
      <Comparison
        listings={[
          listings[0]!,
          {
            ...listings[1]!,
            id: "used-offer",
            condition: "used",
            priceNgwee: 80_000,
          },
        ]}
        selectedListingId="a"
        labels={labels}
        logisticsPillLabels={logisticsPillLabels}
        onSelect={onSelect}
      />,
    );

    expect(screen.getAllByText("Used").length).toBeGreaterThan(0);
    expect(screen.queryAllByText("Refurbished")).toHaveLength(0);
  });

  it("marks the lowest-price offer without inventing comparison when only one seller", () => {
    const onSelect = vi.fn();
    const { rerender } = render(
      <Comparison
        listings={listings}
        selectedListingId="a"
        labels={labels}
        logisticsPillLabels={logisticsPillLabels}
        onSelect={onSelect}
      />,
    );

    expect(screen.getByTestId("comparison-lowest-b")).toBeInTheDocument();
    expect(screen.queryByTestId("comparison-lowest-a")).not.toBeInTheDocument();

    rerender(
      <Comparison
        listings={[listings[0]!]}
        selectedListingId="a"
        labels={labels}
        logisticsPillLabels={logisticsPillLabels}
        onSelect={onSelect}
      />,
    );
    expect(screen.queryByTestId("pdp-comparison")).not.toBeInTheDocument();
  });

  it("renders the distance line only when a distance is known, never the raw template", () => {
    render(
      <Comparison
        listings={listings}
        selectedListingId="a"
        labels={labels}
        logisticsPillLabels={logisticsPillLabels}
        onSelect={vi.fn()}
      />,
    );

    // Listing "a" has coordinates: distance is interpolated.
    expect(screen.getByTestId("comparison-card-a")).toHaveTextContent(/\d.* away/);
    // Listing "b" has no coordinates: no distance line at all.
    expect(screen.getByTestId("comparison-card-b")).not.toHaveTextContent("away");
    expect(document.body).not.toHaveTextContent("{distance}");
  });
});
