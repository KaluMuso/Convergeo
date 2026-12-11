// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { VerticalServiceCard } from "./vertical-service-card";

afterEach(() => {
  cleanup();
});

describe("VerticalServiceCard", () => {
  it("uses the glass card surface", () => {
    render(<VerticalServiceCard title="Home hair braiding" providerName="Lusaka Braids Co." />);

    const card = screen.getByTestId("vertical-service-card");
    expect(card).toHaveClass("v-glass", "v-glass--card");
    expect(card).toHaveAttribute("data-surface", "glass");
    expect(card.className).not.toMatch(/#000|bg-black/);
    expect(screen.getByRole("heading", { name: "Home hair braiding" })).toBeInTheDocument();
    expect(screen.getByText("Lusaka Braids Co.")).toBeInTheDocument();
  });

  it("uses a solid bordered surface for the classic card", () => {
    render(<VerticalServiceCard surface="classic" title="Plumbing call-out" />);

    const card = screen.getByTestId("vertical-service-card");
    expect(card).not.toHaveClass("v-glass");
    expect(card).toHaveClass("border", "border-border", "bg-surface");
    expect(card).toHaveAttribute("data-surface", "classic");
  });

  it("renders an integer ngwee price and a quote when there is no price", () => {
    const { rerender } = render(
      <VerticalServiceCard
        title="Braids"
        fromPriceNgwee={35_000}
        fromPriceLabel="From"
        area="Kabulonga, Lusaka"
      />,
    );

    expect(screen.getByTestId("price-block")).toHaveTextContent("K350.00");
    expect(screen.getByText("From")).toBeInTheDocument();
    expect(screen.getByText("Kabulonga, Lusaka")).toBeInTheDocument();

    rerender(
      <VerticalServiceCard title="Plumbing" fromPriceNgwee={null} quoteLabel="Ask for a quote" />,
    );
    expect(screen.queryByTestId("price-block")).not.toBeInTheDocument();
    expect(screen.getByText("Ask for a quote")).toBeInTheDocument();
  });

  it("shows the free label instead of a zero price", () => {
    render(<VerticalServiceCard title="Advice" isFree freeLabel="Free" fromPriceNgwee={0} />);
    expect(screen.getByText("Free")).toBeInTheDocument();
    expect(screen.queryByTestId("price-block")).not.toBeInTheDocument();
  });

  it("links the browse card and renders detail children", () => {
    render(
      <VerticalServiceCard
        href="/en/s/braids"
        title="Home hair braiding"
        viewLabel="View"
        badges={[{ label: "Preferred" }]}
      />,
    );

    const link = screen.getByRole("link", { name: /Home hair braiding/ });
    expect(link).toHaveAttribute("href", "/en/s/braids");
    expect(screen.getByText("Preferred")).toBeInTheDocument();
    expect(screen.getByText("View")).toBeInTheDocument();
  });

  it("renders a section card with children", () => {
    render(
      <VerticalServiceCard title="About" heading="h2" data-testid="service-about">
        <p>Knotless braids at your home.</p>
      </VerticalServiceCard>,
    );

    expect(screen.getByTestId("service-about").tagName).toBe("ARTICLE");
    expect(screen.getByRole("heading", { level: 2, name: "About" })).toBeInTheDocument();
    expect(screen.getByText("Knotless braids at your home.")).toBeInTheDocument();
  });
});
