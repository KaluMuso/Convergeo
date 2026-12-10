// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({ pathname: "/en/account", search: "" }));

vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useSearchParams: () => new URLSearchParams(nav.search),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));
vi.mock("./sign-out-button", () => ({ SignOutButton: () => null }));

const { AccountNav } = await import("./account-nav");

const labels = {
  ariaLabel: "Account",
  overview: "Overview",
  orders: "Orders",
  returns: "Returns",
  rewards: "Rewards",
  tickets: "Tickets",
  jobs: "Jobs",
  quotes: "Quotes",
  saved: "Saved",
  following: "Following",
  addresses: "Addresses",
  preferences: "Preferences",
  profile: "Profile",
  privacy: "Privacy",
  business: "Business",
  signOut: "Sign out",
  signingOut: "Signing out",
};

function activeNames(): string[] {
  return screen
    .getAllByRole("link")
    .filter((el) => el.getAttribute("aria-current") === "page")
    .map((el) => el.textContent ?? "");
}

afterEach(() => {
  cleanup();
  nav.pathname = "/en/account";
  nav.search = "";
});

describe("AccountNav orders / returns active state", () => {
  it("marks only Orders active on /account/orders", () => {
    nav.pathname = "/en/account/orders";
    render(<AccountNav locale="en" labels={labels} />);
    expect(activeNames()).toEqual(["Orders"]);
  });

  it("marks only Orders active on an order detail page", () => {
    nav.pathname = "/en/account/orders/ord-1";
    render(<AccountNav locale="en" labels={labels} />);
    expect(activeNames()).toEqual(["Orders"]);
  });

  it("marks only Returns active when from=returns", () => {
    nav.pathname = "/en/account/orders";
    nav.search = "from=returns";
    render(<AccountNav locale="en" labels={labels} />);
    expect(activeNames()).toEqual(["Returns"]);
  });

  it("marks neither active elsewhere", () => {
    nav.pathname = "/en/account/tickets";
    render(<AccountNav locale="en" labels={labels} />);
    expect(activeNames()).toEqual(["Tickets"]);
  });
});
