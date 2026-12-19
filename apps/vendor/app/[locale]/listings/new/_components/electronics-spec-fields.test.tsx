import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EMPTY_ELECTRONICS_SPEC } from "@vergeo/config";

import { ElectronicsSpecFields } from "./electronics-spec-fields";

const labels = {
  heading: "Electronics details",
  help: "Help text",
  warranty: "Warranty",
  warrantyPlaceholder: "12 months",
  wattage: "Wattage",
  wattagePlaceholder: "100 W",
  capacity: "Capacity",
  capacityPlaceholder: "200 Ah",
  model: "Model",
  modelPlaceholder: "XYZ",
  installationAvailable: "Installation",
  installationUnset: "Not set",
  installationYes: "Yes",
  installationNo: "No",
  extraDetailsHeading: "Other",
};

afterEach(() => {
  cleanup();
});

describe("ElectronicsSpecFields", () => {
  it("emits installation choice", () => {
    const onChange = vi.fn();
    render(
      <ElectronicsSpecFields values={EMPTY_ELECTRONICS_SPEC} onChange={onChange} labels={labels} />,
    );
    fireEvent.change(screen.getByLabelText(labels.installationAvailable), {
      target: { value: "yes" },
    });
    expect(onChange).toHaveBeenCalledWith({
      ...EMPTY_ELECTRONICS_SPEC,
      installationAvailable: "yes",
    });
  });
});
