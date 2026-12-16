// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, unknown>) =>
    values ? `${key} ${JSON.stringify(values)}` : key,
}));

import { MAX_VALUE_LABEL_LENGTH, validateDraft, type GroupDraft } from "../_lib/variant-matrix";

import { VariantsEditor } from "./variants-editor";

afterEach(cleanup);

const response = {
  listing_id: "l1",
  listing_price_ngwee: 1000,
  stock_mode: "tracked",
  groups: [{ id: "g", name: "Type", display: "pill", values: [{ id: "v", label: "Red" }] }],
  variants: [],
} as never;

describe("variant choice name cap", () => {
  it("caps the input at 40 characters and shows a live counter", async () => {
    render(
      <VariantsEditor
        listingId="l1"
        client={{
          getVariants: vi.fn().mockResolvedValue(response),
          replaceVariants: vi.fn(),
        }}
        imagePublicIds={[]}
        stockTracked
        listingPriceNgwee={1000}
      />,
    );
    const input = await screen.findByTestId("variants-value-0-0");
    expect(input).toHaveAttribute("maxlength", String(MAX_VALUE_LABEL_LENGTH));
    expect(screen.getByText(/valueCounter .*"count":3.*"max":40/)).toBeInTheDocument();
    fireEvent.change(input, { target: { value: "Aquamarine hot potash" } });
    expect(screen.getByText(/valueCounter .*"count":21/)).toBeInTheDocument();
  });

  it("rejects names over 40 characters (counted per character, not byte)", () => {
    const make = (label: string): GroupDraft[] => [
      { key: "g", name: "Type", display: "pill", values: [{ key: "v", label, swatchHex: "" }] },
    ];
    expect(
      validateDraft(make("a".repeat(41)), [], { stockTracked: false })["groups.0.values.0"],
    ).toBe("valueLabelTooLong");
    expect(
      validateDraft(make("a".repeat(40)), [], { stockTracked: false })["groups.0.values.0"],
    ).toBeUndefined();
    // 40 two-byte Bemba/Nyanja characters are fine
    expect(
      validateDraft(make("ń".repeat(40)), [], { stockTracked: false })["groups.0.values.0"],
    ).toBeUndefined();
  });
});
