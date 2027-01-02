// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import catalogMessages from "../../../../../../../packages/i18n/messages/en/catalog.json";
import frCatalog from "../../../../../../../packages/i18n/messages/fr/catalog.json";
import zhCatalog from "../../../../../../../packages/i18n/messages/zh/catalog.json";
import { setStoreStateForTests } from "../cart/cart-store";
import { addCartItem } from "../cart/mini-cart-drawer";

import { type ContactVendorLabels } from "./contact-vendor-button";
import { assertRscSafeGalleryLabels } from "./gallery-labels";
import { PdpInteractiveBody, type ProductListing } from "./pdp-interactive-body";

vi.mock("../cart/mini-cart-drawer", () => ({
  addCartItem: vi.fn().mockResolvedValue({ items: [] }),
  openMiniCart: vi.fn(),
  setLastAddedMessage: vi.fn(),
}));

vi.mock("./pickup-locations", () => ({
  fetchPickupLocations: vi.fn().mockResolvedValue({ branchTracked: false, locations: [] }),
}));

vi.mock("./contact-vendor-button", () => ({
  ContactVendorButton: () => <button type="button" data-testid="pdp-contact-vendor-cta" />,
}));

afterEach(() => {
  cleanup();
});

beforeAll(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  });
});

const listing: ProductListing = {
  id: "listing-1",
  title: "Tecno Spark 20",
  priceNgwee: 1_944_065,
  condition: "new",
  productClass: "A",
  stockMode: "tracked",
  stockQty: 5,
  moq: 1,
  inStock: true,
  leadTimeDays: null,
  vendorCapacityPerWeek: null,
  images: [{ publicId: "demo/categories/mobile-phones", alt: "Tecno Spark 20" }],
  vendor: {
    slug: "demo-vendor",
    displayName: "Demo Vendor",
    preferredBadge: false,
    ratingAvg: null,
    ratingCount: 0,
    landmark: null,
  },
};

function renderBody(
  options: {
    locale?: string;
    catalog?: unknown;
    productImages?: Array<{ publicId: string; alt: string }>;
    listingImages?: Array<{ publicId: string; alt: string }>;
    contactVendorEnabled?: boolean;
    additionalListings?: ProductListing[];
  } = {},
) {
  const locale = options.locale ?? "en";
  const catalog = options.catalog ?? catalogMessages;
  const galleryLabels = {
    empty: "No images yet",
    previous: "Previous image",
    next: "Next image",
  };
  assertRscSafeGalleryLabels(galleryLabels);

  const activeListing: ProductListing = {
    ...listing,
    images: options.listingImages ?? listing.images,
  };
  const listings = [activeListing, ...(options.additionalListings ?? [])];

  return render(
    <NextIntlClientProvider locale={locale} messages={{ catalog }} onError={() => {}}>
      <PdpInteractiveBody
        locale={locale}
        productId="product-1"
        productSlug="tecno-spark-20"
        productImages={options.productImages ?? []}
        listings={listings}
        comparisonListings={
          options.additionalListings
            ? listings.map((offer) => ({
                id: offer.id,
                priceNgwee: offer.priceNgwee,
                condition: offer.condition,
                vendor: {
                  ...offer.vendor,
                  id: offer.vendor.slug,
                  lat: null,
                  lng: null,
                },
                deliveryAvailable: true,
                pickupAvailable: false,
              }))
            : []
        }
        initialListingId={activeListing.id}
        singleVendor={listings.length === 1}
        cloudName="test-cloud"
        galleryLabels={galleryLabels}
        buyBoxLabels={{
          priceLabel: "Price",
          quantityLabel: "Quantity",
          buyBoxAriaLabel: "Purchase options",
          decreaseLabel: "Decrease",
          increaseLabel: "Increase",
          decreaseSymbol: "-",
          increaseSymbol: "+",
          addToCartLabel: "Add to cart",
          addingToCartLabel: "Adding…",
          addToCartErrorLabel: "Could not add to cart.",
          inStockLabel: "In stock",
          outOfStockLabel: "Out of stock",
          alwaysAvailableLabel: "Available",
          singleVendorLabel: "Single vendor",
          conditionNewLabel: "New",
          conditionRefurbishedLabel: "Refurbished",
          conditionUsedLabel: "Used",
          conditionAuthenticityLabel: "Condition & Authenticity",
        }}
        pickupLabels={{
          heading: "Choose a pickup branch",
          selectAria: "Pickup branch",
          placeholder: "Select a branch",
          loading: "Loading pickup branches…",
          loadError: "Could not load pickup branches. Try again.",
          unavailable: "No pickup branch is currently available for this item",
        }}
        comparisonLabels={{
          heading: "Compare",
          vendorCount: "{count} vendors",
          sortLabel: "Sort",
          sortPrice: "Price",
          sortTotal: "Total",
          sortDistance: "Distance",
          price: "Price",
          condition: "Condition",
          distance: "Distance",
          vendor: "Vendor",
          fulfillment: "Fulfillment",
          delivery: "Delivery",
          pickup: "Pickup",
          selectListing: "Select",
          selectedListing: "Selected",
          preferredBadge: "Preferred",
          noReviews: "No reviews",
          rating: "Rating",
          conditionNew: "New",
          conditionRefurbished: "Refurbished",
          conditionUsed: "Used",
          usingFallbackLocation: "Using Lusaka CBD",
          lowestPriceBadge: "Lowest price",
          deliveryFeeFree: "Free delivery",
          deliveryFeePlus: "+{fee} delivery",
          chipCod: "Pay on delivery",
          chipEscrow: "Held by Convergeo",
          readyIn: "Ready in {days} days",
        }}
        vendorLabels={{
          heading: "Seller",
          preferredBadge: "Preferred",
          noReviews: "No reviews",
          viewStore: "View store",
          verified: "Verified seller",
          memberSince: "Member since {date}",
        }}
        trustLabels={{
          delivery: "Delivery available",
          pickup: "Pickup available",
          returns: "Returns policy",
          escrow: "Held in escrow until you confirm",
        }}
        wishlistLabels={{
          add: "Save to wishlist",
          remove: "Remove from wishlist",
          saved: "Saved to wishlist",
        }}
        contactVendorEnabled={options.contactVendorEnabled ?? true}
        contactVendorLabels={catalogMessages.pdp.contactVendor as ContactVendorLabels}
        requestQuoteLabels={
          catalogMessages.pdp.requestQuote as import("./request-quote-button").RequestQuoteLabels
        }
        reportListingLabels={{
          cta: catalogMessages.pdp.reportListing.cta,
          heading: catalogMessages.pdp.reportListing.heading,
          reasonLegend: catalogMessages.pdp.reportListing.reasonLegend,
          detailLabel: catalogMessages.pdp.reportListing.detailLabel,
          detailPlaceholder: catalogMessages.pdp.reportListing.detailPlaceholder,
          submit: catalogMessages.pdp.reportListing.submit,
          cancel: catalogMessages.pdp.reportListing.cancel,
          success: catalogMessages.pdp.reportListing.success,
          signedOut: catalogMessages.pdp.reportListing.signedOut,
          error: catalogMessages.pdp.reportListing.error,
          rateLimited: catalogMessages.pdp.reportListing.rateLimited,
          reasons: [
            {
              value: "counterfeit",
              label: catalogMessages.pdp.reportListing.reasons.counterfeit,
            },
            {
              value: "prohibited",
              label: catalogMessages.pdp.reportListing.reasons.prohibited,
            },
            {
              value: "scam",
              label: catalogMessages.pdp.reportListing.reasons.scam,
            },
            {
              value: "misleading",
              label: catalogMessages.pdp.reportListing.reasons.misleading,
            },
            {
              value: "other",
              label: catalogMessages.pdp.reportListing.reasons.other,
            },
          ],
        }}
        comparisonCodCapNgwee={50_000}
        comparisonCodChipsEnabled
        comparePageLabel="Compare sellers"
      />
    </NextIntlClientProvider>,
  );
}

describe("PdpInteractiveBody gallery (digest 1378788464 regression)", () => {
  it("renders a labelled indicator for a single-image product without crashing", () => {
    renderBody({
      listingImages: [{ publicId: "demo/categories/mobile-phones", alt: "Tecno Spark 20" }],
    });

    expect(screen.getByTestId("gallery-indicator")).toHaveTextContent("Image 1 of 1");
    expect(screen.getByRole("img", { name: "Tecno Spark 20" })).toBeInTheDocument();
    // One image: no previous/next arrows to press.
    expect(screen.queryByRole("button", { name: /previous image/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /next image/i })).not.toBeInTheDocument();
    expect(screen.queryByTestId("pdp-gallery-empty")).not.toBeInTheDocument();
  });

  it("renders multi-image indicator and advances without blank stage", () => {
    renderBody({
      listingImages: [
        { publicId: "demo/phone-a", alt: "Itel A70 front" },
        { publicId: "demo/phone-b", alt: "Itel A70 back" },
      ],
    });

    expect(screen.getByTestId("gallery-indicator")).toHaveTextContent("Image 1 of 2");
    fireEvent.click(screen.getByRole("button", { name: "Next image" }));
    expect(screen.getByTestId("gallery-indicator")).toHaveTextContent("Image 2 of 2");
  });

  it("labels an AI illustration as not the actual product, and only that image", () => {
    renderBody({
      listingImages: [
        { publicId: "listings/v1/real-photo", alt: "Itel A70 front" },
        { publicId: "listings/v1/illustration/ai_abc_1", alt: "Itel A70 drawing" },
      ],
    });

    expect(screen.queryByTestId("pdp-gallery-illustration-label")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Next image" }));
    expect(screen.getByTestId("pdp-gallery-illustration-label")).toHaveTextContent(
      "Illustration, not the actual product",
    );
  });

  it("marks an illustration in the thumbnail strip and in the full-screen view", async () => {
    renderBody({
      listingImages: [
        { publicId: "listings/v1/real-photo", alt: "Itel A70 front" },
        { publicId: "listings/v1/illustration/ai_abc_1", alt: "Itel A70 drawing" },
      ],
    });

    expect(await screen.findByTestId("gallery-thumb-illustration-1")).toBeInTheDocument();
    expect(screen.queryByTestId("gallery-thumb-illustration-0")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("gallery-thumb-1"));
    fireEvent.click(screen.getAllByRole("button", { name: "Open full-screen image viewer" })[0]!);
    expect(await screen.findByTestId("pdp-lightbox-illustration-label")).toHaveTextContent(
      "Illustration, not the actual product",
    );
  });

  it("shows a labelled empty-gallery state when no images exist", () => {
    renderBody({ listingImages: [], productImages: [] });

    expect(screen.getByTestId("pdp-gallery-empty")).toHaveTextContent("No images yet");
    expect(screen.queryByTestId("gallery-thumb-strip")).not.toBeInTheDocument();
  });

  it("localises the indicator via client catalog messages (fr / zh)", () => {
    const { unmount } = renderBody({
      locale: "fr",
      catalog: frCatalog,
      listingImages: [{ publicId: "demo/phone", alt: "Téléphone" }],
    });
    expect(screen.getByTestId("gallery-indicator")).toHaveTextContent("Image 1 sur 1");
    unmount();

    renderBody({
      locale: "zh",
      catalog: zhCatalog,
      listingImages: [{ publicId: "demo/phone", alt: "手机" }],
    });
    expect(screen.getByTestId("gallery-indicator")).toHaveTextContent("第 1/1 张图片");
  });

  it("keeps honest escrow trust copy on the buy box panel", async () => {
    setStoreStateForTests({ cart: null });
    renderBody();
    expect(screen.queryByText("Held in escrow until you confirm")).not.toBeInTheDocument();
    cleanup();
    setStoreStateForTests({
      cart: { online_payments_open: true } as import("../cart/mini-cart-drawer").CartResponse,
    });
    renderBody();
    await waitFor(() => {
      expect(screen.getByText("Held in escrow until you confirm")).toBeInTheDocument();
    });
    cleanup();
    setStoreStateForTests({ cart: null });
  });

  it("loads comparison and carries a selected seller's image and minimum quantity into purchase", async () => {
    vi.mocked(addCartItem).mockClear();
    renderBody({
      additionalListings: [
        {
          ...listing,
          id: "listing-2",
          priceNgwee: listing.priceNgwee + 100,
          moq: 2,
          images: [{ publicId: "demo/second-offer", alt: "Second seller's image" }],
          vendor: {
            ...listing.vendor,
            slug: "second-vendor",
            displayName: "Second Vendor",
          },
        },
      ],
    });
    fireEvent.click(await screen.findByTestId("comparison-card-listing-2"));
    expect(screen.getByRole("img", { name: "Second seller's image" })).toBeInTheDocument();
    const addButton = screen.getByRole("button", { name: "Add to cart" });
    await waitFor(() => expect(addButton).toBeEnabled());
    fireEvent.click(addButton);
    await waitFor(() =>
      expect(addCartItem).toHaveBeenLastCalledWith("listing-2", 2, undefined, undefined),
    );
  });
});

describe("PdpInteractiveBody contact vendor gating (BLK-202)", () => {
  it("hides Contact Vendor when capability is unavailable", () => {
    renderBody({ contactVendorEnabled: false });
    expect(screen.queryByTestId("pdp-contact-vendor-cta")).not.toBeInTheDocument();
  });

  it("renders Contact Vendor when capability is available", async () => {
    renderBody({ contactVendorEnabled: true });
    expect(
      await screen.findByTestId("pdp-contact-vendor-cta", {}, { timeout: 5_000 }),
    ).toBeInTheDocument();
  });
});
