// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PickupLocationPicker } from "./pickup-location-picker";

const labels = {
  heading: "Pickup branch",
  selectAria: "Choose pickup branch",
  placeholder: "Select a branch",
  loading: "Loading…",
  loadError: "Could not load branches",
  unavailable: "No branch available",
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("PickupLocationPicker — branch count", () => {
  it("shows the lone branch name without a dropdown when there is exactly one", () => {
    render(
      <PickupLocationPicker
        locations={[{ id: "branch-1", landmark: "East Park Mall", lat: -15.4, lng: 28.3 }]}
        loading={false}
        loadError={false}
        selectedLocationId="branch-1"
        onSelect={vi.fn()}
        labels={labels}
      />,
    );

    expect(screen.getByTestId("pdp-pickup-location-single")).toHaveTextContent("East Park Mall");
    expect(screen.queryByTestId("pdp-pickup-location-select")).not.toBeInTheDocument();
  });

  it("asks the buyer to choose when two or more branches are available", () => {
    render(
      <PickupLocationPicker
        locations={[
          { id: "branch-1", landmark: "East Park Mall", lat: -15.4, lng: 28.3 },
          { id: "branch-2", landmark: "Manda Hill", lat: -15.41, lng: 28.31 },
        ]}
        loading={false}
        loadError={false}
        selectedLocationId={null}
        onSelect={vi.fn()}
        labels={labels}
      />,
    );

    const select = screen.getByTestId("pdp-pickup-location-select");
    expect(select).toBeInTheDocument();
    expect((select as HTMLSelectElement).value).toBe("");
  });

  it("shows unavailable when there are no branches", () => {
    render(
      <PickupLocationPicker
        locations={[]}
        loading={false}
        loadError={false}
        selectedLocationId={null}
        onSelect={vi.fn()}
        labels={labels}
      />,
    );

    expect(screen.getByTestId("pdp-pickup-location-unavailable")).toBeInTheDocument();
  });
});
