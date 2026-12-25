// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchPilotHideConfig } from "../../../lib/pilot-hide-config";

import ShopLayout from "./layout";

const bottomNavProps = vi.hoisted(() => ({
  lastItems: null as Array<{ key: string }> | null,
}));

vi.mock("../../../lib/pilot-hide-config", () => ({
  fetchPilotHideConfig: vi.fn(),
}));

vi.mock("@vergeo/i18n", () => ({
  loadNamespace: vi.fn().mockResolvedValue({}),
}));

vi.mock("@vergeo/ui/src/icons", () => ({
  IconAccount: () => null,
  IconAsk: () => null,
  IconCart: () => null,
  IconHome: () => null,
  IconOrders: () => null,
  IconSearch: () => null,
}));

vi.mock("next-intl", () => ({
  createTranslator: () => Object.assign((key: string) => key, { raw: (key: string) => key }),
  NextIntlClientProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({ common: {} }),
  setRequestLocale: vi.fn(),
}));

vi.mock("./_components/bottom-nav-client", () => ({
  BottomNavClient: ({ items }: { items: Array<{ key: string }> }) => {
    bottomNavProps.lastItems = items;
    return <div data-testid="bottom-nav" />;
  },
}));

vi.mock("./_components/lazy-install-prompt", () => ({
  LazyInstallPrompt: () => <div data-testid="pwa-update-prompt" />,
}));

vi.mock("./_components/mobile-header-search", () => ({
  MobileHeaderSearch: () => <div data-testid="mobile-search" />,
}));

vi.mock("../_components/top-utility-bar-slot", () => ({
  TopUtilityBarSlot: () => <div data-testid="top-utility-bar" />,
}));

vi.mock("./_components/service-info-bar", () => ({
  ServiceInfoBar: () => <div data-testid="service-info" />,
}));

vi.mock("./_components/shop-header-slot", () => ({
  ShopHeaderSlot: () => <header data-testid="shop-header" />,
}));

vi.mock("./_components/cart/lazy-cart-host-slot-on-other-routes", () => ({
  LazyCartHostSlotOnOtherRoutes: () => <div data-testid="cart-host-slot" />,
}));

vi.mock("../_components/lazy-checkout-messages", () => ({
  LazyCheckoutMessages: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

afterEach(() => {
  cleanup();
  bottomNavProps.lastItems = null;
  vi.restoreAllMocks();
});

const allPilotFlagsOn = {
  wishlist: true,
  vendorImports: true,
  businessBuyers: true,
  vendorCollections: true,
  vendorBulkPrice: true,
  adsFlashDeals: true,
  askVergeo: true,
};

describe("ShopLayout pilot-hide", () => {
  it("omits the Ask bottom-nav tab when ask_vergeo is off", async () => {
    vi.mocked(fetchPilotHideConfig).mockResolvedValue({
      ...allPilotFlagsOn,
      askVergeo: false,
    });
    render(
      await ShopLayout({
        children: <p>Deals</p>,
        params: Promise.resolve({ locale: "en" }),
      }),
    );
    expect(bottomNavProps.lastItems?.map((item) => item.key)).toEqual([
      "home",
      "browse",
      "orders",
      "account",
    ]);
  });
});

describe("ShopLayout PWA updates", () => {
  it("mounts the existing user-triggered service-worker update prompt", async () => {
    vi.mocked(fetchPilotHideConfig).mockResolvedValue(allPilotFlagsOn);
    render(
      await ShopLayout({
        children: <p>Shop content</p>,
        params: Promise.resolve({ locale: "en" }),
      }),
    );

    expect(screen.getByTestId("pwa-update-prompt")).toBeInTheDocument();
    expect(screen.getByTestId("cart-host-slot")).toBeInTheDocument();
    expect(screen.getByText("Shop content")).toBeInTheDocument();
  });
});
