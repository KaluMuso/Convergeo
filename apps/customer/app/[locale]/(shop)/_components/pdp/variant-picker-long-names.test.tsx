// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import bemCatalog from "../../../../../../../packages/i18n/messages/bem/catalog.json";
import enCatalog from "../../../../../../../packages/i18n/messages/en/catalog.json";
import nyaCatalog from "../../../../../../../packages/i18n/messages/nya/catalog.json";

import { VariantPicker } from "./variant-picker";
import {
  shouldUseVariantList,
  type ListingVariantOption,
  type VariantOptionGroup,
} from "./variant-selection";

afterEach(cleanup);

function group(
  id: string,
  labels: string[],
  display: "pill" | "swatch" = "pill",
): VariantOptionGroup {
  return {
    id,
    name: "Type",
    display,
    values: labels.map((label, index) => ({
      id: `${id}-${index}`,
      label,
      swatchHex: display === "swatch" ? "#2E86C1" : null,
    })),
  };
}

function variantsFor(g: VariantOptionGroup): ListingVariantOption[] {
  return g.values.map((value) => ({
    id: `v-${value.id}`,
    sku: null,
    optionValueIds: [value.id],
    priceNgwee: 1000,
    compareAtNgwee: null,
    stockQty: 5,
    inStock: true,
    imagePublicId: null,
  }));
}

function renderPicker(
  g: VariantOptionGroup,
  selected?: string,
  locale: "en" | "bem" | "nya" = "en",
) {
  const catalog = { en: enCatalog, bem: bemCatalog, nya: nyaCatalog }[locale];
  return render(
    <NextIntlClientProvider locale={locale} messages={{ catalog }} onError={() => {}}>
      <VariantPicker
        groups={[g]}
        variants={variantsFor(g)}
        selection={selected ? { [g.id]: selected } : {}}
        onSelect={vi.fn()}
      />
    </NextIntlClientProvider>,
  );
}

describe("shouldUseVariantList", () => {
  it("keeps up to 6 short names as chips", () => {
    expect(shouldUseVariantList(group("a", ["S", "M", "L", "XL", "XXL", "3XL"]))).toBe(false);
  });
  it("switches to a list at 7 options", () => {
    expect(shouldUseVariantList(group("a", ["1", "2", "3", "4", "5", "6", "7"]))).toBe(true);
  });
  it("switches to a list when any name is over 18 characters", () => {
    expect(shouldUseVariantList(group("a", ["Red", "Aquamarine hot potash"]))).toBe(true);
    // exactly 18 stays a chip
    expect(shouldUseVariantList(group("a", ["abcdefghijklmnopqr"]))).toBe(false);
  });
  it("counts accented Bemba/Nyanja characters as one each", () => {
    expect(shouldUseVariantList(group("a", ["ŋgáńdé ńgóló ńshíwé".normalize("NFC")]))).toBe(true);
    expect(shouldUseVariantList(group("a", ["ŋgáńdé ńgóló ńshí".normalize("NFC")]))).toBe(false);
  });
});

describe("VariantPicker long option names", () => {
  it("renders a list with the full name for long names, and a Selected line", () => {
    const g = group("g", ["Aquamarine hot potash", "Red"]);
    renderPicker(g, "g-0");
    const radios = screen.getByTestId("pdp-variant-group-g");
    expect(radios).toHaveAttribute("data-layout", "list");
    expect(within(radios).getByRole("radio", { name: "Aquamarine hot potash" })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    expect(screen.getByTestId("pdp-variant-selected-g")).toHaveTextContent(
      "Selected: Aquamarine hot potash",
    );
  });

  it("uses a list for more than 6 options", () => {
    renderPicker(group("g", ["A", "B", "C", "D", "E", "F", "G"]));
    expect(screen.getByTestId("pdp-variant-group-g")).toHaveAttribute("data-layout", "list");
  });

  it("keeps wrapping chips for short names, never truncated", () => {
    renderPicker(group("g", ["Small", "Medium", "Large"]));
    const container = screen.getByTestId("pdp-variant-group-g");
    expect(container).toHaveAttribute("data-layout", "chips");
    expect(container.className).toContain("flex-wrap");
    const chip = screen.getByTestId("pdp-variant-value-g-0");
    expect(chip.innerHTML).not.toMatch(/truncate|line-clamp|text-ellipsis/);
    expect(chip.className).not.toMatch(/truncate|whitespace-nowrap/);
  });

  it("shows no Selected line until something is chosen", () => {
    renderPicker(group("g", ["Small", "Large"]));
    expect(screen.queryByTestId("pdp-variant-selected-g")).toBeNull();
  });

  it("shows a small swatch next to the name for colour options", () => {
    renderPicker(group("c", ["Aquamarine", "Navy"], "swatch"));
    const chip = screen.getByTestId("pdp-variant-value-c-0");
    expect(within(chip).getByTestId("pdp-variant-swatch-c-0")).toBeInTheDocument();
    expect(chip).toHaveTextContent("Aquamarine");
    expect(chip).toHaveAccessibleName("Aquamarine");
  });

  it("still lets the buyer pick from the list", () => {
    const onSelect = vi.fn();
    const g = group("g", ["Aquamarine hot potash"]);
    render(
      <NextIntlClientProvider locale="en" messages={{ catalog: enCatalog }} onError={() => {}}>
        <VariantPicker groups={[g]} variants={variantsFor(g)} selection={{}} onSelect={onSelect} />
      </NextIntlClientProvider>,
    );
    fireEvent.click(screen.getByRole("radio", { name: "Aquamarine hot potash" }));
    expect(onSelect).toHaveBeenCalledWith("g", "g-0");
  });

  it.each([
    ["bem", "Ubuwafu bwa mu mwenso uwa kufwala", "Mwasala: "],
    ["nya", "Nsalu yokongola yamitundu yambiri", "Mwasankha: "],
  ] as const)(
    "shows long %s strings in full with the localised Selected line",
    (locale, label, prefix) => {
      const g = group("g", [label, "Ntanda"]);
      renderPicker(g, "g-0", locale);
      expect(screen.getByTestId("pdp-variant-group-g")).toHaveAttribute("data-layout", "list");
      expect(screen.getByTestId("pdp-variant-selected-g")).toHaveTextContent(`${prefix}${label}`);
    },
  );
});
