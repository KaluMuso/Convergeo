/** @vitest-environment jsdom */
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import {
  ServiceVerticalExperience,
  type ServiceExperienceItem,
  type ServiceExperienceLabels,
} from "./service-vertical-experience";

afterEach(() => {
  cleanup();
});

const labels: ServiceExperienceLabels = {
  browseTitle: "Services",
  browseLead: "Book trusted help on Convergeo. Pay with Mobile Money.",
  detailBack: "All services",
  fromPrice: "From",
  askQuote: "Ask for a quote",
  free: "Free",
  providerLabel: "Provider",
  areaLabel: "Area",
  about: "About",
  included: "What's included",
  includeMarker: "✓",
  howItWorks: "How booking works",
  howStep1: "You book and pay with Mobile Money.",
  howStep2: "Convergeo holds the payment.",
  howStep3: "It is released when the job is done.",
  escrow: "You pay → Held by Convergeo → Released",
  priceAria: "Price",
  comingSoonBody: "Booking on Convergeo is coming soon.",
  empty: "No services to show yet.",
  viewService: "View",
};

const primaryLabels = {
  book: "Book now",
  comingSoon: "Coming soon",
};

const braids: ServiceExperienceItem = {
  id: "braids",
  href: "/en/s/braids",
  title: "Home hair braiding",
  providerName: "Lusaka Braids Co.",
  area: "Kabulonga, Lusaka",
  fromPriceNgwee: 35_000,
  badges: [{ label: "Preferred" }],
  about: "Knotless braids at your home in Lusaka.",
  includes: ["Hair wash", "Style of your choice"],
};

function renderExperience(
  overrides: Partial<Parameters<typeof ServiceVerticalExperience>[0]> = {},
) {
  return render(
    <ServiceVerticalExperience
      mode="browse"
      labels={labels}
      primaryLabels={primaryLabels}
      items={[braids]}
      flags={{ verticalShellV2: true, servicesLive: true }}
      {...overrides}
    />,
  );
}

describe("ServiceVerticalExperience", () => {
  it("composes glass cards under an ink header on the shared shell", () => {
    renderExperience();

    const header = screen.getByTestId("service-chrome-header");
    expect(header).toHaveClass("bg-display-ink", "text-surface");
    expect(header).toHaveAttribute("data-chrome", "ink");
    expect(header.className).not.toMatch(/#000|bg-black/);
    expect(screen.getByRole("heading", { level: 1, name: "Services" })).toBeInTheDocument();
    expect(screen.getByText(/Mobile Money/)).toBeInTheDocument();

    const card = screen.getByTestId("vertical-service-card");
    expect(card).toHaveClass("v-glass", "v-glass--card");
    expect(screen.getByTestId("vertical-shell")).toBeInTheDocument();
    expect(screen.queryByTestId("vertical-sticky-action-bar")).not.toBeInTheDocument();
  });

  it("keeps the classic surface on a plain header", () => {
    renderExperience({ surface: "classic" });

    const header = screen.getByTestId("service-chrome-header");
    expect(header).not.toHaveClass("bg-display-ink");
    expect(header).toHaveAttribute("data-chrome", "classic");
    expect(screen.getByTestId("vertical-service-card")).not.toHaveClass("v-glass");
    expect(screen.getByTestId("vertical-service-card")).toHaveClass("bg-surface", "border-border");
  });

  it("enables Book now on detail only when both gates are on", () => {
    renderExperience({ mode: "detail", backHref: "/en/services" });

    expect(
      screen.getByRole("heading", { level: 1, name: "Home hair braiding" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("service-about")).toHaveClass("v-glass", "v-glass--card");
    expect(screen.getByText("You pay → Held by Convergeo → Released")).toBeInTheDocument();
    expect(screen.getByText("You book and pay with Mobile Money.")).toBeInTheDocument();

    const button = screen.getByTestId("vertical-primary-action");
    expect(button).toHaveTextContent("Book now");
    expect(button).toBeEnabled();
    expect(screen.queryByTestId("service-coming-soon")).not.toBeInTheDocument();
  });

  it("shows coming soon via the bookable archetype when services are not live", () => {
    renderExperience({
      mode: "detail",
      flags: { verticalShellV2: true, servicesLive: false },
    });

    const button = screen.getByTestId("vertical-primary-action");
    expect(button).toHaveTextContent("Coming soon");
    expect(button).toBeDisabled();
    expect(screen.getByTestId("service-coming-soon")).toHaveTextContent("coming soon");
  });

  it("shows coming soon when shell v2 is off even if services are live", () => {
    renderExperience({
      mode: "detail",
      flags: { verticalShellV2: false, servicesLive: true },
    });

    expect(screen.getByTestId("vertical-primary-action")).toHaveTextContent("Coming soon");
    expect(screen.getByTestId("vertical-primary-action")).toBeDisabled();
  });
});
