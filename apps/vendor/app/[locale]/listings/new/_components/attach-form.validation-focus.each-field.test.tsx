// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import en from "../../../../../../../packages/i18n/messages/en/vendor.json";
import { listingFieldDomId } from "../_lib/listing-form-focus";

const makeClient = () => ({
  suggestProducts: vi.fn(),
  listCategories: vi.fn(),
  getCanonicalPreview: vi.fn(),
  createListing: vi.fn(),
});

const fieldLabels = {
  ...en.listings.fields,
  required: en.listings.errors.required,
  saveDraft: en.listings.quickList.saveDraft,
  savingDraft: en.listings.quickList.savingDraft,
  evidenceDraftNotice: en.listings.quickList.draftNotice,
};

const baseLabels = {
  specHeading: "Specs",
  publish: "Publish listing",
  publishing: "Publishing",
  fields: fieldLabels,
  commission: { heading: "c", body: "{rate}", rate: "5%" } as never,
  submitError: "Submit failed",
  standaloneRequired: "Standalone only",
  publishBlocked: "Complete required fields",
};

const canonicalPreview = {
  product_id: "cat-prod-4410",
  name: "Lintel beam",
  brand: null,
  spec: {},
  category_id: "cat-1",
  category_name: "Build",
  commission: { rate_bps: 500, label: "5%" },
  product_class: "A" as const,
};

async function renderAttach(
  props: Partial<{
    wholesaleEnabled: boolean;
    showProductClassSelect: boolean;
    shopPickupEnabled: boolean;
  }> = {},
): Promise<void> {
  vi.resetModules();
  if (props.shopPickupEnabled) {
    vi.stubEnv("NEXT_PUBLIC_VENDOR_SHOP_PICKUP_ENABLED", "true");
  }
  const client = makeClient();
  client.getCanonicalPreview.mockResolvedValue(canonicalPreview);
  const { AttachForm } = await import("./attach-form");
  render(
    createElement(AttachForm, {
      client,
      productId: "cat-prod-4410",
      wholesaleEnabled: props.wholesaleEnabled ?? false,
      showProductClassSelect: props.showProductClassSelect ?? false,
      onSuccess: vi.fn(),
      onError: vi.fn(),
      labels: baseLabels,
    }),
  );
  await waitFor(() => expect(screen.getByText("Lintel beam")).toBeInTheDocument());
}

function submitForm(): void {
  const publish = screen.queryByRole("button", { name: baseLabels.publish });
  const draft = screen.queryByRole("button", { name: fieldLabels.saveDraft });
  fireEvent.click(publish ?? draft!);
}

async function expectFocusOnField(
  fieldKey: string,
  options?: { role?: string; withinAnchor?: boolean },
): Promise<void> {
  await waitFor(() => {
    const id = listingFieldDomId(fieldKey);
    const byId = document.getElementById(id);
    if (options?.withinAnchor) {
      const anchor = document.querySelector(`[data-listing-field="${fieldKey}"]`);
      expect(anchor).not.toBeNull();
      const control = anchor?.querySelector("input, select, textarea, button");
      expect(document.activeElement).toBe(control);
      expect(control).toHaveAttribute("aria-invalid", "true");
      return;
    }
    expect(byId).not.toBeNull();
    expect(document.activeElement).toBe(byId);
    expect(byId).toHaveAttribute("aria-invalid", "true");
  });
}

describe("AttachForm validation focus — sole field error", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    vi.unstubAllEnvs();
  });

  const cases: Array<{
    fieldKey: string;
    withinAnchor?: boolean;
    wholesaleEnabled?: boolean;
    showProductClassSelect?: boolean;
    shopPickupEnabled?: boolean;
    prepare: () => void;
  }> = [
    {
      fieldKey: "price_ngwee",
      prepare: () => {
        /* empty price only */
      },
    },
    {
      fieldKey: "unit_step_milli",
      prepare: () => {
        fireEvent.change(screen.getByLabelText(fieldLabels.saleUnitLabel), {
          target: { value: "metre" },
        });
        fireEvent.change(document.getElementById(listingFieldDomId("price_ngwee"))!, {
          target: { value: "25" },
        });
        fireEvent.change(document.getElementById(listingFieldDomId("unit_step_milli"))!, {
          target: { value: "" },
        });
      },
    },
    {
      fieldKey: "defect_notes",
      prepare: () => {
        fireEvent.change(document.getElementById(listingFieldDomId("price_ngwee"))!, {
          target: { value: "25" },
        });
        fireEvent.change(screen.getByLabelText(fieldLabels.conditionLabel), {
          target: { value: "used" },
        });
        fireEvent.change(document.getElementById(listingFieldDomId("defect_notes"))!, {
          target: { value: "short" },
        });
      },
    },
    {
      fieldKey: "lead_time_days",
      prepare: () => {
        fireEvent.change(document.getElementById(listingFieldDomId("price_ngwee"))!, {
          target: { value: "25" },
        });
        fireEvent.change(screen.getByLabelText(fieldLabels.fulfilmentLabel), {
          target: { value: "made_to_order" },
        });
      },
    },
    {
      fieldKey: "stock_qty",
      prepare: () => {
        fireEvent.change(document.getElementById(listingFieldDomId("price_ngwee"))!, {
          target: { value: "25" },
        });
        fireEvent.change(document.getElementById(listingFieldDomId("stock_qty"))!, {
          target: { value: "" },
        });
      },
    },
    {
      fieldKey: "fulfilment_options",
      withinAnchor: true,
      shopPickupEnabled: true,
      prepare: () => {
        fireEvent.change(document.getElementById(listingFieldDomId("price_ngwee"))!, {
          target: { value: "25" },
        });
        const delivery = screen.getByLabelText(fieldLabels.optionLusakaDelivery);
        fireEvent.click(delivery);
        expect((delivery as HTMLInputElement).checked).toBe(false);
      },
    },
    {
      fieldKey: "moq",
      wholesaleEnabled: true,
      prepare: () => {
        fireEvent.change(document.getElementById(listingFieldDomId("price_ngwee"))!, {
          target: { value: "25" },
        });
        fireEvent.click(screen.getByRole("switch", { name: fieldLabels.wholesaleLabel }));
        fireEvent.change(document.getElementById(listingFieldDomId("moq"))!, {
          target: { value: "" },
        });
      },
    },
    {
      fieldKey: "vendor_capacity_per_week",
      showProductClassSelect: true,
      prepare: () => {
        fireEvent.change(document.getElementById(listingFieldDomId("price_ngwee"))!, {
          target: { value: "25" },
        });
        fireEvent.change(screen.getByLabelText(fieldLabels.productClassLabel), {
          target: { value: "E" },
        });
        fireEvent.change(document.getElementById(listingFieldDomId("lead_time_days"))!, {
          target: { value: "7" },
        });
      },
    },
  ];

  it.each(cases.map((c) => [c.fieldKey, c] as const))(
    "focuses %s when it is the only invalid field",
    async (fieldKey, config) => {
      await renderAttach({
        wholesaleEnabled: config.wholesaleEnabled,
        showProductClassSelect: config.showProductClassSelect,
        shopPickupEnabled: config.shopPickupEnabled,
      });
      config.prepare();
      submitForm();
      await expectFocusOnField(fieldKey, { withinAnchor: config.withinAnchor });
    },
  );
});
