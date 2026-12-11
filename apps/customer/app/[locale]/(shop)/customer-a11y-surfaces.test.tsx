// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { ThemeProvider } from "@vergeo/ui/src/theme-provider";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../packages/i18n/messages/en/checkout.json";
import commonMessages from "../../../../../packages/i18n/messages/en/common.json";
import searchMessages from "../../../../../packages/i18n/messages/en/search.json";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  useSearchParams: () => new URLSearchParams(),
}));

import { CartLineItem } from "./_components/cart/line-items";
import { QtyStepper } from "./_components/cart/qty-stepper";
import { HeaderThemeToggle } from "./_components/header-theme-toggle";
import { NearMeToggle } from "./_components/search/near-me-toggle";
import { SearchInput } from "./_components/search/search-input";

beforeAll(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }),
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const qtyLabels = {
  decrease: checkoutMessages.cart.qtyDecrease,
  increase: checkoutMessages.cart.qtyIncrease,
  value: checkoutMessages.cart.qtyValue,
  updating: checkoutMessages.cart.updating,
  decreaseSymbol: "-",
  increaseSymbol: "+",
};

const lineLabels = {
  ...qtyLabels,
  unitPrice: checkoutMessages.cart.unitPrice,
  unitPriceMeasured: checkoutMessages.cart.unitPriceMeasured,
  saleUnits: checkoutMessages.cart.saleUnits,
  madeToOrderLeadTime: checkoutMessages.cart.madeToOrderLeadTime,
  lineTotal: checkoutMessages.cart.lineTotal,
  quotedPriceBadge: checkoutMessages.cart.quotedPriceBadge,
  remove: checkoutMessages.cart.remove,
  removeLabel: checkoutMessages.cart.removeLabel,
  saveForLater: checkoutMessages.cart.saveForLater,
  saveForLaterLabel: checkoutMessages.cart.saveForLaterLabel,
  outOfStockLine: checkoutMessages.cart.outOfStockLine,
};

describe("customer route a11y surfaces", () => {
  it("search field and icon actions expose accessible names", () => {
    render(
      <SearchInput
        locale="en"
        labels={{
          placeholder: searchMessages.placeholder,
          submit: searchMessages.submit,
          ariaLabel: searchMessages.input.ariaLabel,
          suggestionsLabel: searchMessages.input.suggestionsLabel,
          noSuggestions: searchMessages.input.noSuggestions,
          recentTitle: searchMessages.recent.title,
        }}
        askLabel={searchMessages.askVergeo.title}
      />,
    );

    expect(
      screen.getByRole("combobox", { name: searchMessages.input.ariaLabel }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: searchMessages.submit })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: searchMessages.askVergeo.title }),
    ).toBeInTheDocument();
  });

  it("cart quantity controls and line removal are labeled for assistive tech", () => {
    render(<QtyStepper value={2} min={1} max={5} labels={qtyLabels} onChange={async () => {}} />);
    expect(screen.getByRole("button", { name: qtyLabels.decrease })).toHaveClass(
      "focus-visible:shadow-focusRing",
    );
    expect(screen.getByRole("button", { name: qtyLabels.increase })).toHaveClass(
      "focus-visible:shadow-focusRing",
    );

    render(
      <CartLineItem
        locale="en"
        item={{
          id: "line-1",
          listing_id: "listing-1",
          vendor_id: "vendor-a",
          qty: 1,
          unit_price_ngwee: 50_000,
          wholesale: false,
          line_total_ngwee: 50_000,
          title_override: "Sample phone",
        }}
        labels={lineLabels}
        onQtyChange={async () => {}}
        onRemove={async () => {}}
      />,
    );

    expect(
      screen.getByRole("button", {
        name: lineLabels.removeLabel.replace("{title}", "Sample phone"),
      }),
    ).toHaveClass("focus-visible:shadow-focusRing");
  });

  it("near-me toggle and header theme control expose stable accessible names", () => {
    render(
      <NearMeToggle
        locale="en"
        labels={{
          enable: searchMessages.nearMe.enable,
          active: searchMessages.nearMe.active,
          locating: searchMessages.nearMe.locating,
          denied: searchMessages.nearMe.denied,
          unsupported: searchMessages.nearMe.unsupported,
          lusakaFallback: searchMessages.nearMe.lusakaFallback,
          clear: searchMessages.nearMe.clear,
          hint: searchMessages.nearMe.hint,
        }}
      />,
    );

    expect(screen.getByTestId("near-me-toggle")).toHaveAttribute(
      "aria-label",
      searchMessages.nearMe.enable,
    );

    render(
      <ThemeProvider>
        <HeaderThemeToggle
          labels={{
            label: commonMessages.theme.label,
            light: commonMessages.theme.light,
            dark: commonMessages.theme.dark,
            system: commonMessages.theme.system,
          }}
        />
      </ThemeProvider>,
    );
    expect(screen.getByTestId("header-theme-toggle")).toHaveAttribute(
      "aria-label",
      `${commonMessages.theme.label}: ${commonMessages.theme.system}`,
    );
  });
});
