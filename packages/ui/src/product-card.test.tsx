// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Badge } from "./badge";
import { ProductCard } from "./product-card";

const LONG_NYANJA_TITLE =
  "Zogulani zogwiritsira ntchito pa msika wa digito ku Zambia ndi ntchito zambiri";

describe("ProductCard", () => {
  afterEach(() => {
    cleanup();
  });

  const baseProps = {
    title: "Wireless Earbuds",
    vendorLabel: "TechHub Lusaka",
    ngwee: 250000,
    rating: 4.2,
    reviewCount: 18,
    reviewCountLabel: "(18)",
    quickAddLabel: "Quick add",
    wishlistLabel: "Add to wishlist",
  };

  it("renders required fields", () => {
    render(<ProductCard {...baseProps} />);
    expect(screen.getByTestId("product-card")).toHaveClass("v-card");
    expect(screen.getByText("Wireless Earbuds")).toBeInTheDocument();
    expect(screen.getByText("TechHub Lusaka")).toBeInTheDocument();
    expect(screen.getByText("K2,500.00")).toBeInTheDocument();
  });

  it("renders a struck compare-at price and discount chip when on sale", () => {
    render(<ProductCard {...baseProps} ngwee={250000} oldNgwee={400000} discountLabel="−38%" />);
    const struck = screen.getByText("K4,000.00");
    expect(struck).toBeInTheDocument();
    expect(struck.className).toMatch(/line-through/);
    expect(screen.getByTestId("product-card-discount")).toHaveTextContent("−38%");
  });

  it("omits the discount chip with no compare-at price", () => {
    render(<ProductCard {...baseProps} />);
    expect(screen.queryByTestId("product-card-discount")).not.toBeInTheDocument();
  });

  it("renders no price line — never a fabricated K0.00 — when ngwee is null", () => {
    render(<ProductCard {...baseProps} ngwee={null} />);
    expect(screen.queryByTestId("price-block")).not.toBeInTheDocument();
    expect(screen.queryByText(/K0\.00/)).not.toBeInTheDocument();
    expect(screen.getByText("Wireless Earbuds")).toBeInTheDocument();
  });

  it("shows stars and a count only when reviews exist", () => {
    const { rerender } = render(<ProductCard {...baseProps} />);
    expect(screen.getByText("(18)")).toBeInTheDocument();
    rerender(
      <ProductCard
        {...baseProps}
        rating={0}
        reviewCount={0}
        noReviewsLabel="No reviews yet"
        reviewCountLabel="(0)"
      />,
    );
    expect(screen.queryByText("No reviews yet")).not.toBeInTheDocument();
    expect(screen.queryByText("(0)")).not.toBeInTheDocument();
  });

  it("renders title, price, then vendor line in a tight padded body", () => {
    render(<ProductCard {...baseProps} density="compact" />);
    const card = screen.getByTestId("product-card");
    const title = screen.getByText("Wireless Earbuds");
    const price = screen.getByTestId("price-block");
    const vendor = screen.getByText("TechHub Lusaka");
    expect(title.compareDocumentPosition(price) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(price.compareDocumentPosition(vendor) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(card.children[1]).toHaveClass("gap-0.5");
  });

  it("renders skeleton variant", () => {
    render(<ProductCard {...baseProps} skeleton />);
    expect(screen.getByTestId("product-card-skeleton")).toBeInTheDocument();
  });

  it("truncates long Nyanja title with line-clamp", () => {
    render(<ProductCard {...baseProps} title={LONG_NYANJA_TITLE} />);
    const heading = screen.getByRole("heading", { level: 3 });
    expect(heading.className).toMatch(/line-clamp-2/);
    expect(heading.textContent).toBe(LONG_NYANJA_TITLE);
  });

  it("lets the seller line wrap to two lines so part of a long shop name always shows", () => {
    render(<ProductCard {...baseProps} vendorLabel="Sold by A Very Long Shop Name Limited" />);
    const line = screen.getByText("Sold by A Very Long Shop Name Limited");
    expect(line.className).toMatch(/line-clamp-2/);
    expect(line.className).not.toMatch(/\btruncate\b/);
    // A one-line seller link keeps its 24px tall row.
    expect(line.className).toMatch(/min-h-6/);
  });

  it("renders an empty media stage when no image is provided", () => {
    render(<ProductCard {...baseProps} />);
    expect(screen.getByTestId("product-card-media-empty")).toBeInTheDocument();
  });

  it("does not render dead wishlist/quick-add controls without handlers", () => {
    render(<ProductCard {...baseProps} />);
    expect(screen.queryByTestId("product-card-wishlist")).not.toBeInTheDocument();
    expect(screen.queryByTestId("product-card-quick-add")).not.toBeInTheDocument();
  });

  it("supports compact density and unavailable state", () => {
    render(<ProductCard {...baseProps} density="compact" unavailable />);
    const card = screen.getByTestId("product-card");
    expect(card).toHaveAttribute("data-density", "compact");
    expect(card).toHaveAttribute("data-unavailable", "true");
    expect(card.firstElementChild).toHaveClass("aspect-[4/3]");
    expect(card.children[1]).toHaveClass("p-[var(--card-pad,var(--sp-2))]");
  });

  it("renders optional meta without inventing content", () => {
    render(<ProductCard {...baseProps} meta={<span>Pickup available</span>} />);
    expect(screen.getByText("Pickup available")).toBeInTheDocument();
  });

  it("fires quick-add and wishlist callbacks", async () => {
    const user = userEvent.setup();
    const onQuickAdd = vi.fn();
    const onWishlistToggle = vi.fn();

    render(
      <ProductCard
        {...baseProps}
        onQuickAdd={onQuickAdd}
        onWishlistToggle={onWishlistToggle}
        badge={<Badge variant="new" label="New" />}
      />,
    );

    await user.click(screen.getByTestId("product-card-quick-add"));
    await user.click(screen.getByTestId("product-card-wishlist"));
    // Quick add sits beside the price, not on the photo (only the heart overlays it).
    const row = screen.getByTestId("product-card-price-row");
    expect(row).toContainElement(screen.getByTestId("product-card-quick-add"));
    expect(row).toContainElement(screen.getByTestId("price-block"));
    // Pinned to the bottom right so it lines up across a row.
    expect(screen.getByTestId("product-card-quick-add")).toHaveClass("self-end", "col-start-2");
    expect(screen.getByTestId("product-card-wishlist").parentElement).not.toBe(row);
    expect(onQuickAdd).toHaveBeenCalledTimes(1);
    expect(onWishlistToggle).toHaveBeenCalledTimes(1);
  });

  it("quick add is a 44px round plus button named after the product", () => {
    render(<ProductCard {...baseProps} onQuickAdd={vi.fn()} />);
    const button = screen.getByTestId("product-card-quick-add");
    expect(button).toHaveAttribute("aria-label", `Quick add: ${baseProps.title}`);
    expect(button).toHaveClass("h-11", "w-11", "rounded-full");
    expect(button).toHaveTextContent("");
    expect(button.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("gives a very long price the full width and moves the plus onto the seller line", () => {
    render(
      <ProductCard {...baseProps} ngwee={123456789} oldNgwee={223456789} onQuickAdd={vi.fn()} />,
    );
    expect(screen.getByTestId("product-card-price-row")).toHaveAttribute("data-stacked", "true");
    expect(screen.getByTestId("price-block")).toHaveClass("min-w-0", "flex-wrap", "col-span-2");
    expect(screen.getByTestId("product-card-quick-add")).toHaveClass("h-11", "w-11", "row-start-2");
  });

  it("keeps ordinary prices on one row with the plus", () => {
    render(<ProductCard {...baseProps} ngwee={12500} oldNgwee={15900} onQuickAdd={vi.fn()} />);
    expect(screen.getByTestId("product-card-price-row")).not.toHaveAttribute("data-stacked");
  });

  it("announces wishlist status changes via a polite live region", () => {
    render(
      <ProductCard
        {...baseProps}
        onWishlistToggle={() => undefined}
        isWishlisted
        wishlistStatusAnnouncement="Saved to wishlist"
      />,
    );
    const status = screen.getByTestId("product-card-wishlist-status");
    expect(status).toHaveAttribute("aria-live", "polite");
    expect(status).toHaveTextContent("Saved to wishlist");
  });

  it("fits two cards in a 360px grid without horizontal overflow", () => {
    const { container } = render(
      <div
        data-testid="grid"
        style={{
          width: 360,
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: 8,
        }}
      >
        <ProductCard {...baseProps} title="Card A" />
        <ProductCard {...baseProps} title="Card B" />
      </div>,
    );

    const grid = screen.getByTestId("grid");
    expect(grid.scrollWidth).toBeLessThanOrEqual(360);
    expect(container.querySelectorAll("[data-testid='product-card']")).toHaveLength(2);
  });
});
