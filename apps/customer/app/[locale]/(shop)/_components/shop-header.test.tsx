// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ThemeProvider } from "@vergeo/ui/src/theme-provider";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TEST_LABELS } from "./mega-menu/test-fixtures";
import { ShopHeader } from "./shop-header";

const usePathname = vi.hoisted(() => vi.fn(() => "/en"));

vi.mock("next/navigation", () => ({
  usePathname: () => usePathname(),
}));

const cartMocks = vi.hoisted(() => ({
  refreshCart: vi.fn().mockResolvedValue(null),
  openMiniCart: vi.fn(),
  setStoreState: vi.fn(),
}));
vi.mock("./cart/mini-cart-drawer", () => cartMocks);

vi.mock("./mega-menu/mega-menu-launcher", () => ({
  MegaMenuLauncher: ({ labels }: { labels: { trigger: string } }) => (
    <button type="button">{labels.trigger}</button>
  ),
}));

vi.mock("./mega-menu/mobile-menu-host", () => ({
  MobileMenuHost: () => null,
  MobileMenuButton: ({ label, onOpen }: { label: string; onOpen: () => void }) => (
    <button type="button" aria-label={label} onClick={onOpen} />
  ),
}));

vi.mock("./desktop-header-search", () => ({
  DesktopHeaderSearch: ({ askLabel }: { askLabel?: string }) => (
    <div role="search">
      Search
      {askLabel ? (
        <button type="button" data-testid="search-ask-vergeo" aria-label={askLabel} />
      ) : null}
    </div>
  ),
}));

vi.mock("./cart/cart-store", () => ({
  useCartStore: () => ({ cart: null }),
  setStoreState: cartMocks.setStoreState,
  getCartItemCount: () => 0,
  CartNavTrigger: ({
    labels,
    cartIcon,
    className,
  }: {
    labels: { openCart: string };
    cartIcon: React.ReactNode;
    className?: string;
  }) => (
    <button
      type="button"
      aria-label={labels.openCart}
      className={className}
      data-testid="cart-nav-trigger"
      onClick={cartMocks.openMiniCart}
    >
      {cartIcon}
    </button>
  ),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  vi.doMock("./cart/mini-cart-drawer", () => cartMocks);
});

const labels = {
  appName: "Convergeo",
  navAriaLabel: "Shop navigation",
  desktopAriaLabel: "Primary navigation",
  searchPlaceholder: "Search products, services, events…",
  searchSubmit: "Search",
  allCategories: "All Categories",
  categoriesPanelAria: "All categories",
  categoriesLoading: "Loading…",
  categoriesEmpty: "Empty",
  viewAllCategories: "View all",
  featuredTitle: "New on Convergeo",
  featuredPromo: "Compare sellers online.",
  featuredPromoCta: "Search marketplace",
  megaMenu: TEST_LABELS,
  fallbackCategoryRoots: {
    electronics: "Electronics & phones",
  },
  directory: "Vendors",
  services: "Services",
  events: "Events",
  askVergeo: "Ask Vergeo",
  account: "Account",
  cart: "Cart",
  cartWithCount: "Cart, {count} items",
  openCart: "Open cart",
  searchInput: {
    placeholder: "Search products, services, events…",
    submit: "Search",
    ariaLabel: "Search",
    suggestionsLabel: "Search suggestions",
    noSuggestions: "No suggestions",
    recentTitle: "Recent searches",
  },
};

describe("ShopHeader", () => {
  afterEach(() => {
    usePathname.mockReturnValue("/en");
  });

  it("drops the mobile search row on the in-page search route", () => {
    usePathname.mockReturnValue("/en/search");
    vi.stubGlobal(
      "matchMedia",
      vi.fn().mockReturnValue({
        matches: false,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      }),
    );
    render(
      <ThemeProvider>
        <ShopHeader
          locale="en"
          labels={{
            ...labels,
            theme: { label: "Theme", light: "Light", dark: "Dark", system: "System" },
          }}
          mobileSearchSlot={<div data-testid="mobile-search-slot" />}
        />
      </ThemeProvider>,
    );
    expect(screen.queryByTestId("mobile-search-slot")).not.toBeInTheDocument();
    expect(screen.getAllByTestId("header-theme-toggle").length).toBeGreaterThan(0);
  });

  it("hides the Services and Events links while their pilot flags are off", () => {
    render(<ShopHeader locale="en" labels={labels} showServices={false} showEvents={false} />);

    expect(screen.getByRole("link", { name: "Vendors" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Services" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Events" })).not.toBeInTheDocument();
  });

  it("hides the search sparkle when ask_vergeo is off", () => {
    render(<ShopHeader locale="en" labels={labels} showAskVergeo={false} />);
    expect(screen.queryByTestId("search-ask-vergeo")).not.toBeInTheDocument();
  });

  it("exposes search-forward primary nav with Directory and without theme control", () => {
    render(<ShopHeader locale="en" labels={labels} />);

    expect(screen.getByTestId("shop-header")).toBeInTheDocument();
    expect(screen.getByRole("search")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Vendors" })).toHaveAttribute("href", "/en/vendors");
    expect(screen.getByRole("link", { name: "Services" })).toHaveAttribute("href", "/en/services");
    expect(screen.getByRole("link", { name: "Events" })).toHaveAttribute("href", "/en/events");
    // Ask Vergeo is the sparkle button inside the search field, not a nav link.
    expect(screen.queryByRole("link", { name: "Ask Vergeo" })).not.toBeInTheDocument();
    expect(screen.getAllByTestId("search-ask-vergeo")[0]).toHaveAccessibleName("Ask Vergeo");
    expect(screen.getAllByRole("link", { name: "Account" })[0]).toHaveAttribute(
      "href",
      "/en/account",
    );
    expect(screen.getAllByTestId("cart-nav-trigger").length).toBeGreaterThan(0);
    expect(screen.getAllByRole("button", { name: "Open cart" }).length).toBeGreaterThan(0);
    expect(screen.queryByRole("link", { name: /browse/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /theme|dark|light/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Supplies" })).not.toBeInTheDocument();
  });

  it("offers a menu button for the drill-down drawer on phones and tablets", () => {
    render(<ShopHeader locale="en" labels={labels} />);
    expect(screen.getAllByRole("button", { name: "Menu" }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("button", { name: "All Categories" }).length).toBeGreaterThan(0);
  });

  it("offers the appearance quick toggle when theme labels are provided", () => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn().mockReturnValue({
        matches: false,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      }),
    );
    render(
      <ThemeProvider>
        <ShopHeader
          locale="en"
          labels={{
            ...labels,
            theme: {
              label: "Theme",
              light: "Light",
              dark: "Dark",
              system: "System",
            },
          }}
        />
      </ThemeProvider>,
    );
    expect(screen.getAllByTestId("header-theme-toggle")[0]).toHaveAccessibleName(/Theme: /);
  });

  it("uses the shared solid black chrome surface (no glass)", () => {
    render(<ShopHeader locale="en" labels={labels} />);
    expect(screen.getByTestId("shop-header")).toHaveClass("v-chrome", "v-chrome--top");
    expect(screen.getByTestId("shop-header")).not.toHaveClass("v-glass");
  });

  it("matches the approved desktop chrome structure snapshot", () => {
    const { container } = render(<ShopHeader locale="en" labels={labels} />);
    expect(container.firstChild).toMatchSnapshot();
  });
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

function scheduledIdle() {
  let run!: () => void;
  const cancel = vi.fn();
  vi.stubGlobal(
    "requestIdleCallback",
    vi.fn((callback: () => void) => {
      run = callback;
      return 7;
    }),
  );
  vi.stubGlobal("cancelIdleCallback", cancel);
  return { run: () => run(), cancel };
}

describe("deferred header cart hydration", () => {
  it("opens the cart before idle loading and cancels a refresh when unmounted during import", async () => {
    const idle = scheduledIdle();
    const module = deferred<typeof cartMocks>();
    const load = vi.fn(() => module.promise);
    vi.doMock("./cart/mini-cart-drawer", load);
    const view = render(<ShopHeader locale="en" labels={labels} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Open cart" })[0]!);
    expect(cartMocks.openMiniCart).toHaveBeenCalledOnce();
    expect(load).not.toHaveBeenCalled();
    expect(cartMocks.refreshCart).not.toHaveBeenCalled();
    act(() => idle.run());
    await waitFor(() => expect(load).toHaveBeenCalledOnce());
    view.unmount();
    expect(idle.cancel).toHaveBeenCalledExactlyOnceWith(7);
    await act(async () => {
      module.resolve(cartMocks);
    });
    expect(cartMocks.refreshCart).not.toHaveBeenCalled();
    expect(cartMocks.setStoreState).not.toHaveBeenCalled();
  });

  it("marks import failure as a load error and can hydrate on the next mounted attempt", async () => {
    const idle = scheduledIdle();
    vi.doMock("./cart/mini-cart-drawer", () => {
      throw new Error("Chunk unavailable");
    });
    const view = render(<ShopHeader locale="en" labels={labels} />);
    act(() => idle.run());
    await waitFor(() =>
      expect(cartMocks.setStoreState).toHaveBeenCalledExactlyOnceWith({
        loading: false,
        loadError: true,
      }),
    );
    expect(cartMocks.refreshCart).not.toHaveBeenCalled();
    view.unmount();
    vi.doMock("./cart/mini-cart-drawer", () => cartMocks);
    render(<ShopHeader locale="en" labels={labels} />);
    act(() => idle.run());
    await waitFor(() => expect(cartMocks.refreshCart).toHaveBeenCalledOnce());
  });
});
