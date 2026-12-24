// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { VendorCard } from "./vendor-card";

const LONG_BEMBA_NAME =
  "Ukusunga kwa malonda ya bukolwe ne fintu ifiletelela abantu abalinga ukutandalila";

describe("VendorCard", () => {
  afterEach(() => {
    cleanup();
  });

  const baseProps = {
    name: "FarmFresh Supplies",
    categoryLabel: "Agriculture",
    locationLabel: "Kabwe, Central Province",
    trust: "sector_verified" as const,
    trustLabel: "Sector Verified",
    tier: "gold" as const,
    tierLabel: "Gold",
    stats: [
      { label: "Products", value: "128" },
      { label: "Rating", value: "4.7" },
      { label: "Orders", value: "540" },
    ],
    ctaLabel: "View store",
  };

  it("renders required fields with trust pill and tier chip", () => {
    render(<VendorCard {...baseProps} />);
    expect(screen.getByTestId("vendor-card")).toBeInTheDocument();
    expect(screen.getByTestId("corner-ribbon-trust")).toHaveTextContent("Sector Verified");
    expect(screen.getByTestId("corner-ribbon-tier")).toHaveTextContent("Gold");
    expect(screen.getByTestId("vendor-stats")).toBeInTheDocument();
  });

  it("renders skeleton variant", () => {
    render(<VendorCard {...baseProps} skeleton />);
    expect(screen.getByTestId("vendor-card-skeleton")).toBeInTheDocument();
  });

  it("truncates long Bemba vendor name", () => {
    render(<VendorCard {...baseProps} name={LONG_BEMBA_NAME} />);
    const heading = screen.getByTestId("vendor-card").querySelector("h3");
    expect(heading).toHaveStyle({ textOverflow: "ellipsis", whiteSpace: "nowrap" });
  });

  it("fires CTA callback", async () => {
    const user = userEvent.setup();
    const onCtaClick = vi.fn();
    render(<VendorCard {...baseProps} onCtaClick={onCtaClick} />);
    await user.click(screen.getByTestId("vendor-card-cta"));
    expect(onCtaClick).toHaveBeenCalledTimes(1);
  });

  describe("compact", () => {
    it("shows name with badge, area and count on one line, one button, no stats block", () => {
      render(
        <VendorCard
          {...baseProps}
          compact
          trust="id_verified"
          trustLabel="Verified"
          avatar={<span data-testid="logo">L</span>}
          productCountLabel="1 product"
        />,
      );
      expect(screen.getByTestId("vendor-card")).toHaveAttribute("data-compact", "true");
      expect(screen.getByTestId("vendor-card-trust")).toHaveTextContent("Verified");
      expect(screen.getByTestId("vendor-card-meta")).toHaveTextContent(
        "Kabwe, Central Province·1 product",
      );
      expect(screen.getByTestId("vendor-card-count")).toHaveTextContent("1 product");
      expect(screen.getByTestId("vendor-card-logo")).toBeInTheDocument();
      expect(screen.queryByTestId("vendor-stats")).toBeNull();
      expect(screen.getByTestId("vendor-card-cta-label")).toHaveTextContent("View store");
    });

    it("keeps the count visible when the area is long and shows preferred and founding badges", () => {
      render(
        <VendorCard
          {...baseProps}
          compact
          name="A very long shop name that must not push the badges out of the card"
          locationLabel="Lusaka · near Manda Hill Shopping Centre main entrance"
          productCountLabel="24 products"
          trust="preferred"
          trustLabel="Preferred shop"
          extraBadge="Founding shop"
        />,
      );
      expect(screen.getByTestId("vendor-card-count")).toHaveTextContent("24 products");
      expect(screen.getByTestId("vendor-card-trust")).toHaveTextContent("Preferred shop");
      expect(screen.getByText("Founding shop")).toBeInTheDocument();
    });

    it("omits the badge for self listed shops and the count when absent", () => {
      render(<VendorCard {...baseProps} compact trust="self_listed" trustLabel="Self" />);
      expect(screen.queryByTestId("vendor-card-trust")).toBeNull();
      expect(screen.getByTestId("vendor-card-meta")).toHaveTextContent(/^Kabwe, Central Province$/);
    });
  });
});
