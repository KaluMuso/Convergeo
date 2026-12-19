import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BusinessBasicsStep } from "./business-basics-step";

import type { BusinessArchetype, BusinessCategory, VendorBusinessType } from "../_lib/types";

const categories = {
  electronics: "Electronics",
  home: "Home",
  fashion_beauty: "Fashion",
  services: "Services",
  groceries: "Groceries",
  other: "Other",
} satisfies Record<BusinessCategory, string>;

const archetypes = {
  market_trader: "Market trader",
  registered_retailer: "Shop",
  service_professional: "Services",
  manufacturer: "Maker",
  importer_wholesaler: "Wholesaler",
  event_organiser: "Events",
} satisfies Record<BusinessArchetype, string>;

const vendorTypes = {
  shop: "Shop",
  wholesaler: "Wholesaler",
  service_provider: "Service provider",
  event_organiser: "Event organiser",
  transporter: "Transporter",
  institution: "Institution",
} satisfies Record<VendorBusinessType, string>;

const baseLabels = {
  heading: "Your shop",
  intro: "Intro",
  nameLabel: "Name",
  namePlaceholder: "Name",
  categoryLabel: "Category",
  categoryPlaceholder: "Choose",
  categories,
  archetypeLabel: "What kind of business are you?",
  archetypePlaceholder: "Choose",
  archetypes,
  vendorTypes,
  continue: "Continue",
  saving: "Saving",
  required: "Required",
};

describe("BusinessBasicsStep type views", () => {
  it("shows six vendor business types when typeViewsMode is on", () => {
    const { container } = render(
      <BusinessBasicsStep
        businessName=""
        businessCategory=""
        businessArchetype=""
        vendorBusinessType=""
        typeViewsMode
        onBusinessNameChange={vi.fn()}
        onBusinessCategoryChange={vi.fn()}
        onBusinessArchetypeChange={vi.fn()}
        onVendorBusinessTypeChange={vi.fn()}
        onContinue={vi.fn()}
        labels={baseLabels}
      />,
    );

    const form = within(container).getByRole("form", { name: /business basics/i });
    const selects = within(form).getAllByRole("combobox");
    const kindSelect = selects[0] as HTMLSelectElement;
    expect(kindSelect.querySelectorAll("option")).toHaveLength(7);
    expect(kindSelect.textContent).toContain("Transporter");
  });

  it("calls onVendorBusinessTypeChange when a type is picked", () => {
    const onVendorBusinessTypeChange = vi.fn();
    const { container } = render(
      <BusinessBasicsStep
        businessName="Acme"
        businessCategory="electronics"
        businessArchetype=""
        vendorBusinessType=""
        typeViewsMode
        onBusinessNameChange={vi.fn()}
        onBusinessCategoryChange={vi.fn()}
        onBusinessArchetypeChange={vi.fn()}
        onVendorBusinessTypeChange={onVendorBusinessTypeChange}
        onContinue={vi.fn()}
        labels={baseLabels}
      />,
    );

    const selects = within(container).getAllByRole("combobox");
    fireEvent.change(selects[0]!, { target: { value: "wholesaler" } });
    expect(onVendorBusinessTypeChange).toHaveBeenCalledWith("wholesaler");
  });
});
