import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { BUSINESS_ARCHETYPES } from "../_lib/types";

import { BusinessBasicsStep } from "./business-basics-step";

const labels = {
  heading: "h",
  intro: "i",
  nameLabel: "name",
  namePlaceholder: "n",
  categoryLabel: "cat",
  categoryPlaceholder: "c",
  categories: {
    electronics: "electronics",
    home: "home",
    fashion_beauty: "fashion",
    services: "services",
    groceries: "groceries",
    other: "other",
  },
  archetypeLabel: "Archetype",
  archetypePlaceholder: "Pick",
  archetypes: Object.fromEntries(BUSINESS_ARCHETYPES.map((k) => [k, `label-${k}`])) as Record<
    (typeof BUSINESS_ARCHETYPES)[number],
    string
  >,
  continue: "Continue",
  saving: "Saving",
  required: "Required",
  continueGateLead: "Complete these to continue:",
  continueGateBusinessName: "Add name",
  continueGateArchetype: "Add archetype",
  continueGateCategory: "Add category",
};

function renderStep(props: { archetype?: string; extended?: boolean }) {
  render(
    <BusinessBasicsStep
      stepEnterKey={0}
      businessName=""
      businessCategory=""
      businessArchetype={props.archetype ?? ""}
      onBusinessNameChange={() => undefined}
      onBusinessCategoryChange={() => undefined}
      onBusinessArchetypeChange={() => undefined}
      onContinue={() => undefined}
      labels={labels}
      showExtendedArchetypes={props.extended}
    />,
  );
}

describe("BusinessBasicsStep archetype options", () => {
  afterEach(cleanup);

  it("hides transporter and institution while the flag is off", () => {
    renderStep({});
    expect(screen.getByText("label-event_organiser")).toBeTruthy();
    expect(screen.queryByText("label-transporter")).toBeNull();
    expect(screen.queryByText("label-institution")).toBeNull();
  });

  it("offers them when the flag is on", () => {
    renderStep({ extended: true });
    expect(screen.getByText("label-transporter")).toBeTruthy();
    expect(screen.getByText("label-institution")).toBeTruthy();
  });

  it("keeps an already-saved extended archetype selectable with the flag off", () => {
    renderStep({ archetype: "transporter" });
    expect(screen.getByText("label-transporter")).toBeTruthy();
  });
});
