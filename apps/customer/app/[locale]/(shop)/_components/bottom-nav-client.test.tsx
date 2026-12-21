// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { usePathname } from "next/navigation";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DEFAULT_PILOT_HIDE_CONFIG } from "../../../../lib/pilot-hide-config";
import { PilotHideProvider } from "../../../../lib/pilot-hide-context";

import { BottomNavClient, shouldRenderShopBottomNav } from "./bottom-nav-client";

import type { ReactNode } from "react";

vi.mock("next/navigation", () => ({
  usePathname: vi.fn(),
}));

vi.mock("./merch-preview-nav", () => ({
  useMerchPreviewToken: () => null,
  withMerchPreviewParam: (href: string) => href,
}));

const bottomNavSpy = vi.hoisted(() => ({
  lastKeys: [] as string[],
}));

vi.mock("@vergeo/ui/src/bottom-nav", () => ({
  BottomNav: ({ items }: { items: Array<{ key: string }> }) => {
    bottomNavSpy.lastKeys = items.map((item) => item.key);
    return <div data-testid="bottom-nav-ui" />;
  },
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const items = [
  { key: "home", href: "/en", label: "Home", icon: null },
  { key: "browse", href: "/en/search", label: "Browse", icon: null },
  { key: "ask", href: "/en/ask", label: "Ask", icon: null },
  { key: "orders", href: "/en/account/orders", label: "Orders", icon: null },
];

const wrap = (ui: ReactNode) => (
  <PilotHideProvider value={DEFAULT_PILOT_HIDE_CONFIG}>{ui}</PilotHideProvider>
);

describe("shouldRenderShopBottomNav", () => {
  it.each([
    ["/en", true],
    ["/en/search", true],
    ["/en/cart", false],
    ["/en/checkout", false],
    ["/en/checkout/pending", false],
    ["/en/p/phone", true],
  ])("pathname %s → %s", (pathname, expected) => {
    expect(shouldRenderShopBottomNav(pathname, "en")).toBe(expected);
  });
});

describe("BottomNavClient", () => {
  it("does not mount on cart or checkout routes", () => {
    vi.mocked(usePathname).mockReturnValue("/en/checkout");
    const { container: checkout } = render(
      wrap(<BottomNavClient items={items} ariaLabel="Nav" locale="en" />),
    );
    expect(checkout).toBeEmptyDOMElement();

    vi.mocked(usePathname).mockReturnValue("/en/cart");
    const { container: cart } = render(
      wrap(<BottomNavClient items={items} ariaLabel="Nav" locale="en" />),
    );
    expect(cart).toBeEmptyDOMElement();
  });

  it("renders on ordinary shop routes", () => {
    vi.mocked(usePathname).mockReturnValue("/en");
    render(wrap(<BottomNavClient items={items} ariaLabel="Nav" locale="en" />));
    expect(screen.getByTestId("bottom-nav-ui")).toBeInTheDocument();
    expect(bottomNavSpy.lastKeys).toContain("ask");
  });

  it("drops a stale Ask tab when pilot-hide context has ask_vergeo off", () => {
    vi.mocked(usePathname).mockReturnValue("/en/deals");
    render(
      <PilotHideProvider value={{ ...DEFAULT_PILOT_HIDE_CONFIG, askVergeo: false }}>
        <BottomNavClient items={items} ariaLabel="Nav" locale="en" />
      </PilotHideProvider>,
    );
    expect(bottomNavSpy.lastKeys).toEqual(["home", "browse", "orders"]);
  });
});
